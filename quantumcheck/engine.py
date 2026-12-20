"""Evidence review for scheduled Amazon S3 uploads.

Local only. This module makes no network calls and collects no logs.

The reviewer chooses one of three levels. Each level names the evidence it
needs. A level is never lowered on the reviewer's behalf: if its evidence is
missing, the decision is HOLD and the reason says what is missing.

  1  Observed encryption
     Input: CloudTrail events.
     Counts the key exchange on the upload requests that were recorded.
     Says nothing about uploads that are absent from the export.

  2  Corroborated coverage
     Input: the customer's schedule, CloudTrail events from a trail the
     customer controls, and what S3 reports about each finished object.
     Compares the scheduled runs, logged operations and S3 part counts.
     Needs no change to the upload client.

  3  Request-level verification
     Input: everything in level 2 plus receipts captured by the upload client.
     Matches each request one to one by request ID and reviews retry counts
     and the completion list.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

PUT = "PutObject"
START = "CreateMultipartUpload"
PART = "UploadPart"
END = "CompleteMultipartUpload"
OPS = (PUT, START, PART, END)
HYBRID = frozenset({"X25519MLKEM768", "SecP256r1MLKEM768"})
CLASSICAL = frozenset({"x25519", "secp256r1", "secp384r1"})

# AWS hosts stamp events with their own clocks. Allow a small gap when ordering them.
SKEW = timedelta(seconds=5)

LEVELS = {1: "Observed encryption", 2: "Corroborated coverage", 3: "Request-level verification"}

CLAIMS = {
    1: ("Every upload request recorded in the supplied export used hybrid post-quantum key "
        "exchange on the connection that ended at Amazon S3."),
    2: ("The recorded upload requests used hybrid key exchange on the S3 connection. "
        "The schedule, observed operations and S3 object facts agree for each run."),
    3: ("The scheduled runs and S3 object facts agree with the recorded uploads. Each "
        "recorded upload request used hybrid key exchange at S3 and matched one client "
        "receipt by request ID. The client reported zero retries."),
}

LIMITS = {
    1: ("Says nothing about uploads that are missing from the export. Coverage of scheduled "
        "uploads is not assessed at this level."),
    2: ("A part count alone cannot prove which parts were included. "
        "Cannot see a transmission that left no log record, such as an attempt that never "
        "reached S3. Does not cover a connection that ends at a proxy, or any download."),
    3: ("Relies on receipts supplied by the uploader. Cannot detect activity that the receipts, "
        "the log and the object facts all omit. Does not cover a connection that ends at a "
        "proxy, or any download."),
}

# Reviewer confirmations required from level 2 upward. An absent or false value holds the decision.
GATES = {
    "direct": "direct path unconfirmed",
    "same_scope": "scope changed or unknown",
    "separate_custody": "custody unconfirmed",
    "settled": "delivery window open",
    "export_reviewed": "export scope unconfirmed",
}

# Every reason this module can report. Tests fail if a reason outside this list appears.
REASONS = tuple(GATES.values()) + (
    "unresolved destination", "object timestamp conflict", "object version conflict",
    "part list conflict", "invalid completion evidence",
    "no upload events observed", "classical observed", "unknown observed",
    "missing event ID", "conflicting event ID",
    "no schedule", "event outside the schedule", "unscheduled object",
    "object facts missing", "object modified outside the window",
    "unexpected operation", "failed or inconsistent event", "unsupported caller",
    "unexpected principal", "account or region mismatch", "classical exchange",
    "unknown exchange", "invalid event ID", "ambiguous events",
    "upload event missing", "upload repeated", "unexpected multipart operation",
    "start event missing", "start event repeated", "completion event missing",
    "completion event repeated", "unexpected PutObject", "upload ID missing or not unique",
    "part number not logged", "part repeated", "part event missing",
    "more parts than the object holds", "inconsistent operation times",
    "level 3 requires client receipts", "unscheduled receipt", "invalid operation",
    "unexpected part", "ambiguous upload ID", "completion list unavailable",
    "completion list differs from the object's part count", "unplanned operation",
    "ambiguous receipts", "missing receipt", "receipt target mismatch",
    "retry history requires review", "part absent or ETag mismatch",
    "ambiguous or missing request ID", "missing event", "wrong API operation",
    "upload ID conflict", "part number conflict", "invalid response fields",
    "request ID conflict", "missing event request ID", "unattributed event",
)


def text(x):
    return isinstance(x, str) and bool(x.strip())


def time_utc(x):
    if not text(x) or not x.endswith("Z") or "T" not in x:
        raise ValueError("UTC time required")
    return datetime.fromisoformat(x[:-1] + "+00:00").astimezone(timezone.utc)


def service(e):
    """True when the caller is not a plain IAM user or role session."""
    ident = e.get("userIdentity")
    return (not isinstance(ident, dict) or "invokedBy" in ident
            or ident.get("type") not in ("IAMUser", "AssumedRole"))


def caller_ok(e, principal):
    """Match an IAM user or exact session ARN, or the role behind an assumed-role session."""
    if service(e):
        return False
    ident = e["userIdentity"]
    if ident.get("arn") == principal:
        return True
    context = ident.get("sessionContext")
    issuer = context.get("sessionIssuer") if isinstance(context, dict) else None
    return (ident.get("type") == "AssumedRole" and isinstance(issuer, dict)
            and issuer.get("arn") == principal)


def tls(e):
    """Classify the key exchange of any event from its own tlsDetails."""
    details = e.get("tlsDetails")
    if service(e) or not isinstance(details, dict):
        return "unknown"
    key = details.get("keyExchange")
    if not text(key):
        return "unknown"
    if key in HYBRID and details.get("tlsVersion") == "TLSv1.3":
        return "hybrid"
    return "classical" if key in CLASSICAL else "unknown"


def kind(e):
    """upload: one of the four write calls. read: a read-only call. other: anything else."""
    api = (e.get("eventSource") == "s3.amazonaws.com" and e.get("eventType") == "AwsApiCall"
           and e.get("eventCategory") == "Data")
    if api and e.get("eventName") in OPS:
        return "upload"
    if api and e.get("readOnly") is True:
        return "read"
    return "other"


def part_number(params):
    """Return the part number CloudTrail logged for an UploadPart call, or None."""
    n = params.get("partNumber")
    if isinstance(n, str) and n.isascii() and n.isdigit():
        n = int(n)
    return n if type(n) is int and 1 <= n <= 10000 else None


def _validate(job):
    if any(not text(job[k]) for k in ("run", "bucket", "key", "account", "region", "principal")):
        raise ValueError("Invalid job")
    if time_utc(job["start"]) >= time_utc(job["end"]):
        raise ValueError("Invalid window")


def _distinct(logs, issues):
    """Collapse an exact redelivery. Distinct or conflicting events are all kept."""
    unique, bad_ids, rows = {}, set(), []
    for e in logs:
        eid = e.get("eventID")
        if not text(eid):
            issues.add("missing event ID")
        elif eid in unique:
            if unique[eid] == e:
                continue
            bad_ids.add(eid)
            issues.add("conflicting event ID")
        else:
            unique[eid] = e
        rows.append(e)
    return rows, bad_ids


def _audit(e, job, bad_ids):
    found = set()
    if (e.get("errorCode") is not None or e.get("errorMessage") is not None
            or e.get("readOnly") is True):
        found.add("failed or inconsistent event")
    if service(e):
        found.add("unsupported caller")
    elif not caller_ok(e, job["principal"]):
        found.add("unexpected principal")
    if e.get("recipientAccountId") != job["account"] or e.get("awsRegion") != job["region"]:
        found.add("account or region mismatch")
    if tls(e) != "hybrid":
        found.add(tls(e) + " exchange")
    if not text(e.get("eventID")) or e["eventID"] in bad_ids:
        found.add("invalid event ID")
    return found


def _listing(parts):
    """Return {part number: ETag} from a completion list, or None if it is unusable."""
    if not isinstance(parts, list) or not parts:
        return None
    result, previous = {}, 0
    for pair in parts:
        if (not isinstance(pair, list) or len(pair) != 2 or type(pair[0]) is not int
                or pair[0] <= previous or pair[0] > 10000 or not text(pair[1])):
            return None
        previous = pair[0]
        result[pair[0]] = pair[1]
    return result


def _receipts(job, obj, rs, by_request, ups, refs, upload_runs, errors, steps, good):
    """Level 3. Match the uploader's receipts to the cloud events of one scheduled upload."""
    by_operation = defaultdict(list)
    for r in rs:
        if r.get("op") not in OPS or (r["op"] == PART and type(r.get("part")) is not int):
            errors.add("invalid operation")
            continue
        if r["op"] != PART and "part" in r:
            errors.add("unexpected part")
        by_operation[(r["op"], r.get("part"))].append(r)

    listing = None
    if obj is not None and obj["parts"] > 0:
        ids = {r.get("upload") for r in rs}
        if len(ids) != 1 or any(not text(v) or len(upload_runs[v]) != 1 for v in ids):
            errors.add("ambiguous upload ID")
        ends = by_operation.get((END, None), [])
        listing = _listing(ends[0].get("parts")) if len(ends) == 1 else None
        if listing is None:
            # Without the completion list, compare the part receipts that do exist.
            errors.add("completion list unavailable")
            numbers = sorted({n for op, n in by_operation if op == PART})
        else:
            numbers = sorted(listing)
            if len(listing) != obj["parts"]:
                errors.add("completion list differs from the object's part count")
        expected = [(START, None)] + [(PART, n) for n in numbers] + [(END, None)]
    else:
        expected = [(PUT, None)]
    if set(by_operation) - set(expected):
        errors.add("unplanned operation")

    for op, n in expected:
        matches = by_operation.get((op, n), [])
        problems = set()
        if len(matches) != 1:
            problems.add("ambiguous receipts" if matches else "missing receipt")
        else:
            r = matches[0]
            if r.get("bucket") != job["bucket"] or r.get("key") != job["key"]:
                problems.add("receipt target mismatch")
            if type(r.get("retries")) is not int or r["retries"] != 0:
                problems.add("retry history requires review")
            if op == PART and listing is not None and (
                    not text(r.get("etag")) or r["etag"] != listing.get(n)):
                problems.add("part absent or ETag mismatch")
            rid = r.get("request")
            if not text(rid) or refs[rid] != 1:
                problems.add("ambiguous or missing request ID")
            else:
                found = by_request.get(rid, [])
                if len(found) != 1:
                    problems.add("ambiguous events" if found else "missing event")
                else:
                    e = found[0]
                    params = e["requestParameters"]
                    if e.get("eventName") != op:
                        problems.add("wrong API operation")
                    # These fields can be absent. Compare any reported values.
                    if "uploadId" in params and params["uploadId"] != r.get("upload"):
                        problems.add("upload ID conflict")
                    if op == PART and "partNumber" in params and part_number(params) != n:
                        problems.add("part number conflict")
                    response = e.get("responseElements")
                    if response is not None and not isinstance(response, dict):
                        problems.add("invalid response fields")
                    elif response and response.get("x-amz-request-id", rid) != rid:
                        problems.add("request ID conflict")
        if problems:
            steps[(op, n)] |= problems
            if op == PART:
                good.discard(n)

    if any(not text(e.get("requestID")) for e in ups):
        errors.add("missing event request ID")
    if set(by_request) - {r.get("request") for r in rs if text(r.get("request"))}:
        errors.add("unattributed event")


def _logged_parts(event):
    """Return part numbers and optional ETags when CloudTrail includes the completion body."""
    body = event["requestParameters"]["CompleteMultipartUpload"]
    entries = body.get("Part") if isinstance(body, dict) else None
    if isinstance(entries, dict):
        entries = [entries]
    if not isinstance(entries, list) or not entries:
        return None
    numbers, previous = {}, 0
    for entry in entries:
        if not isinstance(entry, dict):
            return None
        number = entry.get("PartNumber")
        if type(number) is float and number.is_integer():
            number = int(number)
        number = part_number({"partNumber": number})
        if not number or number <= previous or ("ETag" in entry and not text(entry["ETag"])):
            return None
        previous = number
        numbers[number] = entry.get("ETag")
    return numbers


def _check_parts(obj, seen, last, receipts, errors, steps):
    """Do not infer a missing part number from a gap. S3 permits sparse numbering."""
    expected = []
    if "part_numbers" in obj:
        expected.append(set(obj["part_numbers"]))
    logged = None
    if len(last) == 1 and "CompleteMultipartUpload" in last[0]["requestParameters"]:
        logged = _logged_parts(last[0])
        if logged is None:
            errors.add("invalid completion evidence")
        else:
            expected.append(set(logged))
    ends = [r for r in receipts if r.get("op") == END]
    listing = _listing(ends[0].get("parts")) if len(ends) == 1 else None
    if listing:
        expected.append(set(listing))
        if logged:
            for n in logged.keys() & listing.keys():
                if logged[n] and logged[n].strip('"') != listing[n].strip('"'):
                    steps[(PART, n)].add("part absent or ETag mismatch")
    if not expected:
        if len(seen) < obj["parts"]:
            steps[(PART, None)].add("part event missing")
        return
    if any(len(numbers) != obj["parts"] or numbers != expected[0] for numbers in expected):
        errors.add("part list conflict")
        return
    for n in expected[0] - seen.keys():
        steps[(PART, n)].add("part event missing")
    for n in seen.keys() - expected[0]:
        steps[(PART, n)].add("part list conflict")


def _jobs(level, plan, objects, rows, bad_ids, receipts, issues):
    """Levels 2 and 3. Account for every required request of every scheduled upload."""
    if not plan:
        issues.add("no schedule")
    jobs, windows, spans = {}, {}, defaultdict(list)
    for job in plan:
        _validate(job)
        if job["run"] in jobs:
            raise ValueError("Duplicate job")
        jobs[job["run"]] = job
        windows[job["run"]] = (time_utc(job["start"]), time_utc(job["end"]))
        spans[(job["bucket"], job["key"])].append(windows[job["run"]])
    for group in spans.values():
        group.sort()
        if any(first[1] > second[0] for first, second in zip(group, group[1:])):
            raise ValueError("Overlapping schedule")

    facts = {}
    for o in objects:
        if (not text(o["run"]) or type(o["parts"]) is not int or not 0 <= o["parts"] <= 10000
                or o["run"] in facts):
            raise ValueError("Invalid object facts")
        time_utc(o["modified"])
        if "part_numbers" in o:
            nums = o["part_numbers"]
            if (not isinstance(nums, list) or len(nums) != o["parts"]
                    or any(type(n) is not int or not 1 <= n <= 10000 for n in nums)
                    or nums != sorted(set(nums))):
                raise ValueError("Invalid part numbers")
        if "version" in o and not text(o["version"]):
            raise ValueError("Missing version")
        if o["run"] not in jobs:
            issues.add("unscheduled object")
        facts[o["run"]] = o

    # Place every write on the run whose destination and window it falls in.
    placed = defaultdict(list)
    for e in rows:
        if kind(e) == "read":
            continue
        params = e.get("requestParameters")
        run = None
        if isinstance(params, dict):
            try:
                when = time_utc(e.get("eventTime"))
            except ValueError:
                when = None
            for name, job in jobs.items():
                if (when is not None and params.get("bucketName") == job["bucket"]
                        and params.get("key") == job["key"]
                        and windows[name][0] <= when < windows[name][1]):
                    run = name
                    break
        if run is None:
            issues.add("event outside the schedule")
        else:
            placed[run].append(e)

    # An upload session belongs to one object. The same ID under two runs is contradictory.
    sessions = defaultdict(set)
    for name, events in placed.items():
        for e in events:
            if text(e["requestParameters"].get("uploadId")):
                sessions[e["requestParameters"]["uploadId"]].add(name)

    refs, upload_runs, by_run = Counter(), defaultdict(set), defaultdict(list)
    for r in receipts or []:
        if r["run"] not in jobs:
            issues.add("unscheduled receipt")
        if text(r.get("request")):
            refs[r["request"]] += 1
        if text(r.get("upload")):
            upload_runs[r["upload"]].add(r["run"])
        by_run[r["run"]].append(r)

    detail = []
    for number, (run, job) in enumerate(jobs.items(), 1):
        errors, steps, good = set(), defaultdict(set), set()
        obj = facts.get(run)
        start, end = windows[run]
        mine = placed[run]
        ups = [e for e in mine if kind(e) == "upload"]
        if len(ups) != len(mine):
            errors.add("unexpected operation")
        if obj is None:
            errors.add("object facts missing")
        elif not start <= time_utc(obj["modified"]) < end:
            errors.add("object modified outside the window")

        # One entry per request. Two events that share a request ID are contradictory evidence.
        by_request, reqs = defaultdict(list), []
        for e in ups:
            rid = e.get("requestID")
            if text(rid):
                by_request[rid].append(e)
                if len(by_request[rid]) > 1:
                    continue
            reqs.append(e)
        if any(len(v) > 1 for v in by_request.values()):
            errors.add("ambiguous events")

        for e in ups:
            found = _audit(e, job, bad_ids)
            if found:
                name = e.get("eventName")
                number_logged = part_number(e["requestParameters"]) if name == PART else None
                steps[(name, number_logged)] |= found

        if obj is not None:
            anchor = START if obj["parts"] else PUT
            unique_anchor = sum(e["eventName"] == anchor for e in reqs) == 1
            for e in reqs:
                if unique_anchor and e["eventName"] == anchor and abs(
                        time_utc(e["eventTime"]) - time_utc(obj["modified"])) > timedelta(minutes=5):
                    errors.add("object timestamp conflict")
                response = e.get("responseElements")
                if (e["eventName"] in (PUT, END) and "version" in obj
                        and isinstance(response, dict) and "x-amz-version-id" in response
                        and response["x-amz-version-id"] != obj["version"]):
                    errors.add("object version conflict")

        names = Counter(e.get("eventName") for e in reqs)
        if obj is None:
            if not reqs:
                errors.add("upload event missing")
        elif obj["parts"] == 0:
            if names[PUT] == 0:
                steps[(PUT, None)].add("upload event missing")
            if names[PUT] > 1:
                steps[(PUT, None)].add("upload repeated")
            if names[START] or names[PART] or names[END]:
                errors.add("unexpected multipart operation")
        else:
            if names[START] != 1:
                steps[(START, None)].add(
                    "start event repeated" if names[START] else "start event missing")
            if names[END] != 1:
                steps[(END, None)].add(
                    "completion event repeated" if names[END] else "completion event missing")
            if names[PUT]:
                errors.add("unexpected PutObject")
            chain = [e for e in reqs if e.get("eventName") in (PART, END)]
            ids = {e["requestParameters"].get("uploadId") for e in chain}
            if chain and (len(ids) != 1 or not all(text(v) for v in ids)
                          or any(len(sessions[v]) > 1 for v in ids)):
                errors.add("upload ID missing or not unique")
            seen = defaultdict(list)
            for e in reqs:
                if e.get("eventName") == PART:
                    n = part_number(e["requestParameters"])
                    if n is None:
                        errors.add("part number not logged")
                    else:
                        seen[n].append(e)
            for n, events in seen.items():
                if len(events) > 1:
                    steps[(PART, n)].add("part repeated")
            if len(seen) < obj["parts"]:
                errors.add("part event missing")
            elif len(seen) > obj["parts"]:
                errors.add("more parts than the object holds")
            first = [e for e in reqs if e.get("eventName") == START]
            last = [e for e in reqs if e.get("eventName") == END]
            _check_parts(obj, seen, last, by_run[run], errors, steps)
            if len(first) == 1 and len(last) == 1:
                t0, t1 = time_utc(first[0]["eventTime"]), time_utc(last[0]["eventTime"])
                if t0 - SKEW > t1:
                    errors.add("inconsistent operation times")
                for n, events in seen.items():
                    if any(not t0 - SKEW <= time_utc(e["eventTime"]) <= t1 + SKEW
                           for e in events):
                        steps[(PART, n)].add("inconsistent operation times")
            good = {n for n, events in seen.items()
                    if len(events) == 1 and not steps.get((PART, n))}

        if level == 3:
            if receipts is None:
                errors.add("level 3 requires client receipts")
            else:
                _receipts(job, obj, by_run[run], by_request, ups, refs, upload_runs,
                          errors, steps, good)

        steps = {where: why for where, why in steps.items() if why}
        reasons = set(errors).union(*steps.values())
        order = sorted(steps, key=lambda w: (OPS.index(w[0]) if w[0] in OPS else len(OPS),
                                             w[1] or 0))
        detail.append(dict(
            position=number, linked=not reasons,
            parts_in_object=obj["parts"] if obj else 0, parts_matched=len(good),
            review_parts=sorted({n for op, n in steps if op == PART and n is not None}),
            review_steps=[dict(operation=op, part=n, reasons=sorted(steps[(op, n)]))
                          for op, n in order],
            reasons=sorted(reasons)))
        issues |= reasons
    return detail


def review(level, scope, plan, objects, logs, receipts=None):
    """Review a bundle at the level the reviewer chose.

    The report holds counts, plan positions, part numbers and predefined reasons.
    It never repeats a bucket, key, account, principal, request ID or run label.
    """
    if type(level) is not int or level not in LEVELS:
        raise ValueError("Choose level 1, 2 or 3")
    if (not isinstance(scope, dict) or not all(isinstance(x, list) for x in (plan, objects, logs))
            or not (receipts is None or isinstance(receipts, list))):
        raise ValueError("Invalid input layout")

    issues, notes = set(), set()
    rows, bad_ids = _distinct(logs, issues)
    if any(e.get("_scope_unresolved") or (
            e.get("eventSource") == "s3.amazonaws.com" and e.get("eventName") in OPS
            and kind(e) != "upload") for e in rows):
        issues.add("unresolved destination")
    uploads = [e for e in rows if kind(e) == "upload"]
    observed = Counter(tls(e) for e in uploads)
    reads = Counter(tls(e) for e in rows if kind(e) == "read")
    if not uploads:
        issues.add("no upload events observed")
    if observed["classical"]:
        issues.add("classical observed")
    if observed["unknown"]:
        issues.add("unknown observed")
    if reads["classical"]:
        notes.add("classical read observed")

    detail = []
    if level >= 2:
        issues |= {reason for key, reason in GATES.items() if scope.get(key) is not True}
        detail = _jobs(level, plan, objects, rows, bad_ids, receipts if level == 3 else None, issues)
    linked = sum(d["linked"] for d in detail)
    if level >= 2 and linked != len(plan) and not issues:
        raise ValueError("Unresolved link")

    # Say plainly which supplied evidence this level did not look at.
    unused = []
    if level == 1:
        unused += [name for name, given in (("schedule", plan), ("object facts", objects)) if given]
    if level < 3 and receipts is not None:
        unused.append("client receipts")

    decision = "HOLD" if issues else "SUPPORTED"
    if level == 1:
        coverage = "not assessed"
    else:
        coverage = "established" if decision == "SUPPORTED" else "not established"
    return dict(
        decision=decision, level=level, level_name=LEVELS[level],
        claim=CLAIMS[level] if decision == "SUPPORTED" else None,
        limits=LIMITS[level], coverage=coverage,
        planned=len(plan) if level >= 2 else None, linked=linked if level >= 2 else None,
        observed=len(uploads), hybrid=observed["hybrid"], classical=observed["classical"],
        unknown=observed["unknown"],
        reads=dict(hybrid=reads["hybrid"], classical=reads["classical"], unknown=reads["unknown"]),
        other_events=sum(1 for e in rows if kind(e) == "other"),
        not_evaluated=unused, reasons=sorted(issues), notes=sorted(notes), jobs=detail)
