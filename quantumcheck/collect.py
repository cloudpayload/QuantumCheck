"""Assemble a review bundle from files the reviewer already holds. No network access.

Inputs
  plan      JSON list of scheduled uploads or None for a pre-scoped S3 export
  logs      a folder of CloudTrail log files as delivered (.json.gz or .json)
  objects   a folder holding one saved `aws s3api get-object-attributes` answer
            per run, named <run>.json
  receipts  optional JSON list of client receipts, needed for level 3
  scope     optional JSON object of reviewer confirmations

The collector keeps every S3 event recorded for a scheduled destination, whatever
its time or outcome, so that failures, repeats, later overwrites and reads stay
visible. It never filters by key exchange. It records the SHA-256 of every log
file it reads. It leaves the source files untouched.
"""
import gzip
import hashlib
import io
import json
import re
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from .engine import OPS, text

LOG_LIMIT = 256 * 1024 * 1024
SCOPE_KEYS = ("direct", "same_scope", "separate_custody", "settled", "export_reviewed")
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
ETAG_PARTS = re.compile(r"-(\d+)\"?$")


def utc(value):
    """Return a timestamp as YYYY-MM-DDTHH:MM:SSZ. Accepts ISO 8601 and RFC 1123 forms."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing time")
    cleaned = value.strip()
    try:
        when = datetime.fromisoformat(cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned)
    except ValueError:
        try:
            when = parsedate_to_datetime(cleaned)
        except (TypeError, ValueError):
            raise ValueError("Unrecognized time") from None
    if when.tzinfo is None:
        raise ValueError("Time zone required")
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def object_facts(run, answer):
    """Reduce one GetObjectAttributes or HeadObject answer to what the review needs."""
    if not isinstance(answer, dict):
        raise ValueError("Invalid object answer")
    described = answer.get("ObjectParts", {})
    if not isinstance(described, dict) or not text(answer.get("ETag")):
        raise ValueError("Invalid object parts or missing ETag")
    counts = [d[k] for d, k in ((described, "TotalPartsCount"), (answer, "PartsCount")) if k in d]
    if any(type(n) is not int or not 0 <= n <= 10000 or n != counts[0] for n in counts):
        raise ValueError("Invalid or conflicting part count")
    sizes = [answer[k] for k in ("ObjectSize", "ContentLength") if k in answer]
    if any(type(n) is not int or n < 0 or n != sizes[0] for n in sizes):
        raise ValueError("Invalid object size")
    if not counts and (not sizes or described):
        raise ValueError("Insufficient object facts")
    parts = counts[0] if counts else 0
    suffix = ETAG_PARTS.search(answer["ETag"])
    if suffix and int(suffix.group(1)) != parts:
        raise ValueError("ETag indicates a different part count")
    facts = dict(run=run, parts=parts, modified=utc(answer.get("LastModified")))
    if "VersionId" in answer:
        if not text(answer["VersionId"]):
            raise ValueError("Invalid version")
        facts["version"] = answer["VersionId"]
    if (described.get("IsTruncated", False) is not False
            or described.get("PartNumberMarker", 0) not in (0, "0")):
        raise ValueError("Supply a complete object part listing")
    if "Parts" in described:
        entries = described["Parts"]
        if not isinstance(entries, list) or len(entries) != parts:
            raise ValueError("Incomplete object part list")
        numbers = [d.get("PartNumber") if isinstance(d, dict) else None for d in entries]
        if (any(type(n) is not int or not 1 <= n <= 10000 for n in numbers)
                or sorted(set(numbers)) != numbers):
            raise ValueError("Invalid object part list")
        facts["part_numbers"] = numbers
    return facts


def _distinct(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def _reject(_):
    raise ValueError("Invalid JSON number")


def loads(data):
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=_distinct, parse_constant=_reject)


def _read(path):
    with path.open("rb") as f:
        raw = f.read(LOG_LIMIT + 1)
    if len(raw) > LOG_LIMIT:
        raise ValueError("Source file too large")
    data = raw
    if path.name.endswith(".gz"):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            data = stream.read(LOG_LIMIT + 1)
    if len(data) > LOG_LIMIT:
        raise ValueError("Uncompressed file too large")
    return loads(data), hashlib.sha256(raw).hexdigest(), len(raw)


def _select(event, destinations, all_s3):
    """Keep possible in-scope writes with absent or conflicting destination fields."""
    params = event.get("requestParameters")
    params = params if isinstance(params, dict) else {}
    pair = params.get("bucketName"), params.get("key")
    complete = all(text(v) for v in pair)
    resources = event.get("resources") or []
    if not isinstance(resources, list):
        raise ValueError("Invalid resources")
    objects = set()
    for entry in resources:
        if not isinstance(entry, dict):
            raise ValueError("Invalid resource")
        arn = entry.get("ARN")
        if text(arn) and re.match(r"^arn:[^:]+:s3:::[^/]+/", arn):
            objects.add(tuple(arn.split(":::", 1)[1].split("/", 1)))
    if not all_s3:
        if complete and pair not in destinations and not objects.intersection(destinations):
            return None
        if not complete and objects and objects.isdisjoint(destinations) and not (
                text(pair[0]) and any(b == pair[0] for b, _ in destinations)):
            return None
    if event.get("eventName") in OPS or (event.get("eventCategory") == "Data"
                                          and event.get("readOnly") is not True):
        if not complete or (objects and objects != {pair}):
            return dict(event, _scope_unresolved=True)
    elif not all_s3 and not complete and not objects.intersection(destinations):
        return None
    return event


def collect(plan, log_dir, object_dir=None, receipts=None, scope=None):
    """Return a bundle ready for review. Raises ValueError on input it cannot trust."""
    all_s3 = plan is None
    if all_s3:
        if object_dir is not None or receipts is not None:
            raise ValueError("Object answers and receipts need a schedule")
        plan = []
    elif not plan:
        raise ValueError("Empty plan. Use --all-s3 for a pre-scoped export")
    if not isinstance(plan, list) or any(not isinstance(job, dict) for job in plan):
        raise ValueError("Invalid plan")
    if scope is None:
        scope = dict.fromkeys(SCOPE_KEYS, False)  # nothing is confirmed until the reviewer says so
    if (not isinstance(scope, dict) or set(scope) != set(SCOPE_KEYS)
            or any(type(v) is not bool for v in scope.values())):
        raise ValueError("Scope must hold exactly the five confirmations as true or false")
    if receipts is not None and not isinstance(receipts, list):
        raise ValueError("Invalid receipts")

    destinations = {(job["bucket"], job["key"]) for job in plan}
    if any(not text(bucket) or not text(key) for bucket, key in destinations):
        raise ValueError("Invalid destination")
    log_dir = Path(log_dir)
    if not log_dir.is_dir() or (object_dir is not None and not Path(object_dir).is_dir()):
        raise ValueError("Folder not found")
    logs, files, counts = [], [], Counter()
    names = sorted(p for p in log_dir.rglob("*")
                   if p.is_file() and p.name.endswith((".json", ".json.gz")))
    for path in names:
        content, digest, size = _read(path)
        records = content.get("Records") if isinstance(content, dict) else None
        if (isinstance(content, dict) and "Records" not in content
                and text(content.get("digestStartTime"))):
            counts["files_skipped"] += 1
            continue
        if not isinstance(records, list):
            raise ValueError("Unrecognized CloudTrail file")
        kept = 0
        for e in records:
            if not isinstance(e, dict) or not text(e.get("eventSource")):
                raise ValueError("Invalid record")
            if e["eventSource"] != "s3.amazonaws.com":
                counts["events_not_s3"] += 1
                continue
            selected = _select(e, destinations, all_s3)
            if selected is None:
                counts["events_other_destinations"] += 1
            else:
                logs.append(selected)
                counts["unresolved"] += bool(selected.get("_scope_unresolved"))
                kept += 1
        files.append(dict(file=path.relative_to(log_dir).as_posix(), sha256=digest, bytes=size,
                          records=len(records), kept=kept))

    objects, missing, evidence = [], [], []
    for job in plan:
        run = job["run"]
        if not isinstance(run, str) or not SAFE_NAME.fullmatch(run):
            raise ValueError("Run labels may use letters, digits, dot, underscore and hyphen")
        path = Path(object_dir) / f"{run}.json" if object_dir is not None else None
        if path is None or not path.is_file():
            missing.append(run)
            continue
        answer, digest, size = _read(path)
        facts = object_facts(run, answer)
        for label, expected in (("Bucket", job["bucket"]), ("Key", job["key"])):
            if label in answer and answer[label] != expected:
                raise ValueError("Object target differs from the plan")
        objects.append(facts)
        evidence.append(dict(run=run, file=path.name, sha256=digest, bytes=size,
                             expected_bucket=job["bucket"], expected_key=job["key"],
                             target_in_answer="Bucket" in answer and "Key" in answer,
                             version=facts.get("version")))

    bundle = dict(scope=scope, plan=plan, objects=objects, logs=logs)
    if receipts is not None:
        bundle["receipts"] = receipts
    bundle["sources"] = dict(
        files=files, files_skipped=counts["files_skipped"], events_kept=len(logs),
        events_not_s3=counts["events_not_s3"],
        events_other_destinations=counts["events_other_destinations"],
        objects_missing=missing, objects=evidence, unresolved=counts["unresolved"],
        selection="all S3" if all_s3 else "scheduled destinations")
    return bundle


def summary(bundle):
    """Return a short account of what was read. It holds counts only."""
    s = bundle["sources"]
    records = sum(f["records"] for f in s["files"])
    size = sum(f["bytes"] for f in s["files"])
    lines = [
        f"log files read: {len(s['files'])} ({size} bytes, {records} records)",
        f"log files skipped: {s['files_skipped']}",
        f"possible writes with unresolved destinations: {s['unresolved']}",
        f"events kept for {s['selection']}: {s['events_kept']}",
        f"events for other destinations: {s['events_other_destinations']}",
        f"events from other services: {s['events_not_s3']}",
        f"runs with object facts: {len(bundle['objects'])} of {len(bundle['plan'])}",
        f"client receipts: {'supplied' if 'receipts' in bundle else 'not supplied'}",
    ]
    if records:
        lines.append(f"average stored bytes per record: {size / records:.0f}")
    return "\n".join(lines)


def inspect(bundle):
    """Summarize what the events in a bundle contain, to check the method's assumptions.

    The answer holds counts, AWS field values and client user agents. It repeats no
    bucket, key, account, principal or request ID.
    """
    operations, exchanges, agents, fields = Counter(), Counter(), Counter(), Counter()
    for e in bundle["logs"]:
        name = str(e.get("eventName"))
        operations[name] += 1
        details = e.get("tlsDetails")
        details = details if isinstance(details, dict) else {}
        exchanges[f"{details.get('tlsVersion')} {details.get('keyExchange')}"] += 1
        agents[str(e.get("userAgent"))] += 1
        params = e.get("requestParameters")
        params = params if isinstance(params, dict) else {}
        fields["events"] += 1
        fields["events with tlsDetails"] += bool(details)
        fields["events with requestID"] += bool(e.get("requestID"))
        fields["events with an error"] += e.get("errorCode") is not None
        if name == "UploadPart":
            fields["UploadPart events"] += 1
            fields["UploadPart events with partNumber"] += "partNumber" in params
            fields["UploadPart events with uploadId"] += "uploadId" in params
        if name == "CompleteMultipartUpload":
            fields["CompleteMultipartUpload events"] += 1
            fields["CompleteMultipartUpload events with uploadId"] += "uploadId" in params
    return dict(operations=dict(sorted(operations.items())),
                key_exchange=dict(sorted(exchanges.items())),
                user_agents=dict(sorted(agents.items())), fields=dict(fields),
                object_part_counts=sorted(o["parts"] for o in bundle["objects"]),
                receipts=len(bundle["receipts"]) if "receipts" in bundle else None)
