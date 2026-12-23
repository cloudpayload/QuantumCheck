"""Community Edition. Identify transfers without retaining object names, caller IDs or file bodies."""
from collections import Counter
import re

from .aws_common import Issue, PageError, pages
from .engine import END, _distinct, kind, text, tls

_BUCKET = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{1,253}[a-zA-Z0-9]")


def bucket_list(client, regions):
    buckets, issues = {}, []
    incomplete = False
    try:
        # A paginated request asks S3 to include BucketRegion.
        for page in pages(client, "list_buckets", MaxBuckets=1000):
            rows = page.get("Buckets")
            if not isinstance(rows, list):
                incomplete = True
                continue
            for row in rows:
                name = row.get("Name") if isinstance(row, dict) else None
                region = row.get("BucketRegion") if isinstance(row, dict) else None
                if (not isinstance(name, str) or not _BUCKET.fullmatch(name)
                        or not isinstance(region, str) or not region):
                    incomplete = True
                    continue
                if region in regions:
                    buckets[name] = region
    except PageError as exc:
        issues.append(Issue("S3", "global", f"Could not finish listing buckets ({exc.reason}).",
                            "Ask IT to check s3:ListAllMyBuckets and the AWS SDK version."))
    if incomplete:
        issues.append(Issue("S3", "global", "Some bucket names or regions could not be confirmed.",
                            "Check the bucket list with IT and use a current AWS SDK."))
    return buckets, issues


def transfers(events, buckets, account, issues, *, failure_sources=None):
    """Keep file-carrying calls only. Never treat multipart control records as data.

    An optional in-memory list collects the source of each failed completion
    for the workload resolver. Never include that list in an exported report.
    """
    quality = set()
    rows, conflicts = _distinct(events, quality)
    result, excluded = [], Counter()
    failed_completions = 0
    for event in rows:
        op, params = event.get("eventName"), event.get("requestParameters")
        bucket = params.get("bucketName") if isinstance(params, dict) else None
        if (event.get("recipientAccountId") != account or not isinstance(bucket, str) or
                bucket not in buckets or event.get("awsRegion") != buckets[bucket]):
            excluded["outside the bucket scope"] += 1
            continue
        eid = event.get("eventID")
        identity = event.get("userIdentity")
        reliable = (text(eid) and eid not in conflicts and isinstance(identity, dict)
                    and not any(k in identity for k in ("invokedByDelegate", "onBehalfOf")))
        if "errorCode" in event or "errorMessage" in event:
            if (op == END and kind(event) == "upload" and event.get("readOnly", False) is False
                    and (text(event.get("errorCode")) or text(event.get("errorMessage")))):
                failed_completions += 1
                if failure_sources is not None:
                    failure_sources.append((bucket, identity if reliable else None))
            excluded["failed or incomplete"] += 1
            continue
        if (op in ("PutObject", "UploadPart") and kind(event) == "upload"
                and event.get("readOnly", False) is False):
            direction = "upload"
        elif op == "GetObject" and kind(event) == "read":
            direction = "download"
        else:
            excluded["other operations"] += 1
            continue
        if (str(params.get("key", "")).startswith("quantumcheck-probe/")
                and "QuantumCheck/" in str(event.get("userAgent", ""))):
            excluded["reported test calls"] += 1
            continue
        result.append((bucket, direction, tls(event) if reliable else "unknown",
                       identity if reliable else None, event["eventTime"]))
    if failed_completions and failure_sources is None:
        issues.append(Issue("S3", "selected regions",
                            f"Failed attempts to finish a multipart upload · {failed_completions}.",
                            "Ask IT to check the retry history and confirm the completed file."))
    if excluded:
        detail = ", ".join(f"{n} {label}" for label, n in sorted(excluded.items()))
        issues.append(Issue("S3", "selected regions", f"Excluded S3 events · {detail}.",
                            "Review these records separately if they matter to your business."))
    if quality:
        issues.append(Issue("S3", "selected regions", "Some event identifiers were missing or conflicting.",
                            "Check the original records before relying on this sample."))
    return result, failed_completions
