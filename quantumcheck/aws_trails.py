"""Sample existing, same-account CloudTrail delivery files without writing them to disk."""
import gzip
import io
import re
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from itertools import islice, zip_longest

from .aws_common import Issue, PageError, request
from .collect import loads
from .engine import time_utc

MAX_REGIONS, MAX_LISTS, MAX_FILES = 40, 64, 120
LOOKBACK_DAYS = (1, 7, 30)
MIB = 1024 * 1024
COMPRESSED, EXPANDED, TOTAL = 2 * MIB, 8 * MIB, 32 * MIB
REGION = re.compile(r"[a-z]{2}(?:-[a-z0-9]+)+-[0-9]+")
BUCKET = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
TOKEN = re.compile(r"[A-Za-z0-9._-]+")
NARROW = "Ask IT to check the original CloudTrail files around a known transfer time."
FOCUS = ("For a recent transfer, rerun with --days 1. For older transfers, ask IT to check "
         "the original records around the transfer time.")
LOG_ACCESS = "Ask IT to verify read access to the trail folder and its encryption key."


def _destination(trail, account):
    """Only direct, account-owned trails and ordinary general-purpose bucket names."""
    if not isinstance(trail, dict) or trail.get("IsOrganizationTrail") is not False:
        return None
    arn = trail.get("TrailARN")
    if not isinstance(arn, str) or not re.fullmatch(
            rf"arn:aws(?:-[a-z0-9-]+)?:cloudtrail:{REGION.pattern}:{account}:trail/[\w.-]+", arn):
        return None
    bucket = trail.get("S3BucketName")
    if (not isinstance(bucket, str) or not BUCKET.fullmatch(bucket) or ".." in bucket
            or re.fullmatch(r"[0-9.]+", bucket)
            or bucket.endswith(("-s3alias", "--ol-s3", "--x-s3", "--table-s3", ".mrap"))):
        return None
    base = trail.get("S3KeyPrefix", "")
    if not isinstance(base, str) or len(base) > 700:
        return None
    if base and any(part in (".", "..") or not TOKEN.fullmatch(part) for part in base.split("/")):
        return None
    return bucket, (base + "/" if base else "") + f"AWSLogs/{account}/CloudTrail/"


def _round_robin(groups):
    for batch in zip_longest(*groups):
        yield from (item for item in batch if item is not None)


def _locations(session, account, regions, warn):
    groups = []
    for region in regions:
        try:
            client = session.client("cloudtrail", region_name=region)
            trails = request(client, "describe_trails", includeShadowTrails=True).get("trailList")
        except PageError as exc:
            warn(region, f"Could not list trails ({exc.reason}).", "Ask IT to check CloudTrail list access.")
            continue
        if not isinstance(trails, list):
            warn(region, "AWS returned an incomplete trail list.", NARROW)
            continue
        paths = {}
        for trail in trails:
            dest = _destination(trail, account)
            if dest:
                paths[(region, *dest)] = None
            else:
                warn("global", "Some trails were outside the supported account or folder layout.",
                     "Ask IT for a scoped export if logs go to a central or organization trail.")
        groups.append(paths)
    return list(_round_robin(groups))


def _spread(items):
    """Take the newest first, then cover older parts of an ordered list evenly."""
    if items:
        yield items[0]
    if len(items) > 1:
        yield items[-1]
    spans = deque([(1, len(items) - 1)])
    while spans:
        left, right = spans.popleft()
        if left < right:
            middle = (left + right - 1) // 2
            yield items[middle]
            spans.extend(((left, middle), (middle + 1, right)))


def _day_order(files):
    # Avoid concentrating on one unusually busy hour. Each time bucket represents
    # an hour of delivery time, relative to the instant when this run started.
    hours = defaultdict(list)
    for entry in files:
        hours[entry[0] // 60].append(entry)
    return _round_robin([_spread(sorted(hours[h])) for h in _spread(sorted(hours))])


def _recent_files(session, account, paths, since, now, limit, warn, stats):
    """Bound listing cost and rotate among locations, 24-hour periods and hours."""
    days = (now - since).days
    advice = FOCUS if days > 1 else NARROW
    # A rolling N-day window overlaps N+1 UTC date folders. Start with today's
    # folder for each location. Offset older dates so a cap need not erase the
    # same days from every location. Pagination shares the same request budget.
    earlier = list(_spread(list(range(1, days + 1))))
    if len(paths) > MAX_LISTS:
        stats["limit_reached"] = True
        warn("global", "Some locations exceeded the trail listing limit.", NARROW)
        paths = paths[:MAX_LISTS]
    queue = deque((loc, now, None) for loc in paths)
    for turn in range(days):
        queue.extend((loc, now - timedelta(days=earlier[(turn + i) % days]), None)
                     for i, loc in enumerate(paths))
    clients = {}
    choices = {loc: defaultdict(list) for loc in paths}
    seen = set()
    for _ in range(MAX_LISTS):
        if not queue:
            break
        loc, day, token = queue.popleft()
        region, bucket, root = loc
        folder = f"{root}{region}/{day:%Y/%m/%d}/"
        stem = f"{account}_CloudTrail_{region}_{day:%Y%m%d}"
        pattern = re.compile(re.escape(folder + stem) + r"T([0-9]{4})Z_[A-Za-z0-9]{16}\.json\.gz")
        args = {"Bucket": bucket, "ExpectedBucketOwner": account, "Prefix": folder, "MaxKeys": 1000}
        if token:
            args["ContinuationToken"] = token
        elif day == since:
            args["StartAfter"] = f"{folder}{stem}T{since:%H%M}Z"
        try:
            if region not in clients:
                clients[region] = session.client("s3", region_name=region)
            stats["lists"] += 1
            page = request(clients[region], "list_objects_v2", **args)
        except PageError as exc:
            warn(region, f"Could not list CloudTrail files ({exc.reason}).", LOG_ACCESS)
            continue
        if page.get("IsTruncated"):
            next_token = page.get("NextContinuationToken")
            if isinstance(next_token, str) and next_token and next_token != token:
                # On a busy current day, ascending listings can omit the newest
                # files. Give today's second page one early turn per location.
                if day == now and not token:
                    queue.insert(len(paths), (loc, day, next_token))
                else:
                    queue.append((loc, day, next_token))
            else:
                warn(region, "The trail file listing was incomplete.", NARROW)
        objects = page.get("Contents", [])
        if not isinstance(objects, list) or len(objects) > args["MaxKeys"]:
            warn(region, "The trail file listing was incomplete.", NARROW)
            continue
        for obj in objects:
            key = obj.get("Key") if isinstance(obj, dict) else None
            match = pattern.fullmatch(key) if isinstance(key, str) else None
            if not match:
                continue
            clock = match[1]
            if (clock[:2] > "23" or clock[2:] > "59"
                    or day == now and clock > now.strftime("%H%M")
                    or day == since and clock < since.strftime("%H%M")):
                continue
            size, etag = obj.get("Size"), obj.get("ETag")
            if (type(size) is not int or not 0 < size <= COMPRESSED
                    or not isinstance(etag, str) or not re.fullmatch(r'[!-~]{1,160}', etag)):
                warn(region, "A trail file was too large or missing metadata.", NARROW)
                if type(size) is int and size > COMPRESSED:
                    stats["limit_reached"] = True
                continue
            # Deduplicate pagination overlaps without retaining long path names.
            file_id = (loc, day, key[len(folder) + len(stem):])
            if file_id in seen:
                continue
            seen.add(file_id)
            stats["files_listed"] += 1
            delivery = day.replace(hour=int(clock[:2]), minute=int(clock[2:]), second=0, microsecond=0)
            minutes = int((now - delivery).total_seconds() // 60)
            period = min(days - 1, minutes // 1440)
            choices[loc][period].append((minutes, key, size, etag))
        # At most two rolling periods overlap a UTC folder. Keep only candidates
        # that could be selected, even if this folder has thousands of log files.
        for period, entries in choices[loc].items():
            if len(entries) > limit:
                choices[loc][period] = list(islice(_day_order(entries), limit))
    if queue:
        stats["limit_reached"] = True
        warn("global", "The trail listing limit was reached. Some logs were not listed.", advice)
    if stats["files_listed"] > limit:
        stats["limit_reached"] = True
        warn("global", f"The file sample limit is {limit}. More logs were available than were checked.", advice)

    active = [(loc, periods) for loc, periods in choices.items() if periods]

    def by_location(index, loc, periods):
        region, bucket, _ = loc
        # Take the newest available file per location first. Stagger the other
        # days so a tight global budget does not pick identical days everywhere.
        order = list(_spread(sorted(periods)))
        offset = 1 + index * (len(order) - 1) // len(active)
        order = order[:1] + order[offset:] + order[1:offset]
        groups = [_day_order(periods[d]) for d in order]
        for minutes, key, size, etag in _round_robin(groups):
            yield clients[region], region, bucket, key, size, etag, min(days - 1, minutes // 1440)

    return _round_robin([by_location(i, *entry) for i, entry in enumerate(active)])


def _download(client, account, bucket, key, size, etag, allowance):
    # IfMatch rejects a changed object between listing and retrieval.
    result = request(client, "get_object", Bucket=bucket, Key=key,
                     ExpectedBucketOwner=account, IfMatch=etag)
    body = result["Body"]
    try:
        if result.get("ContentLength") != size:
            raise ValueError("Unexpected file size")
        raw = body.read(size + 1)
        if len(raw) != size:
            raise ValueError("Incomplete file")
    finally:
        body.close()
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        return stream.read(allowance + 1)


def _events(data, account, region, since, now, warn):
    payload = loads(data)
    if not isinstance(payload, dict) or not isinstance(payload.get("Records"), list):
        raise ValueError("Invalid trail file")
    selected = []
    for event in payload["Records"]:
        if not isinstance(event, dict):
            warn(region, "Some trail records were unreadable.", NARROW)
            continue
        if event.get("eventSource") != "s3.amazonaws.com" or event.get("eventCategory") != "Data":
            continue
        if event.get("recipientAccountId") != account or event.get("awsRegion") != region:
            warn(region, "Some S3 records were outside the selected account or region.", NARROW)
            continue
        try:
            stamp = time_utc(event.get("eventTime"))
        except (ValueError, OverflowError):
            warn(region, "Some S3 records had unclear timestamps.", NARROW)
            continue
        if since <= stamp <= now:
            selected.append(event)
    return selected


def sample_logs(session, account, regions, now, *, max_files=MAX_FILES, days=7, stats=None):
    """Return S3 events, issues and the count of successfully parsed log files.

    Optional stats summarize eligible files, sampled rolling delivery days, S3
    list attempts and in-scope S3 data events before matching to the buckets.
    Delivery windows are independent of the per-event time check.
    """
    if (not isinstance(account, str) or not re.fullmatch(r"[0-9]{12}", account)
            or not isinstance(now, datetime) or now.utcoffset() is None
            or type(days) is not int or days not in LOOKBACK_DAYS
            or stats is not None and not isinstance(stats, dict)
            or type(max_files) is not int or max_files <= 0):
        raise ValueError("Invalid trail scope")
    regions = list(dict.fromkeys(regions))
    if any(not isinstance(r, str) or not REGION.fullmatch(r) for r in regions):
        raise ValueError("Invalid region")
    now = now.astimezone(timezone.utc)
    since = now - timedelta(days=days)
    if stats is None:
        stats = {}
    stats.update(files_listed=0, days_sampled=0, lists=0, events=0, limit_reached=False)
    sampled = set()
    limit = min(max_files, MAX_FILES)
    issues = {}

    def warn(region, detail, action):
        issues[(region, detail)] = Issue("S3", region, detail, action)

    if len(regions) > MAX_REGIONS:
        stats["limit_reached"] = True
        warn("global", "The trail region limit was reached.", NARROW)
    paths = _locations(session, account, regions[:MAX_REGIONS], warn)
    files = _recent_files(session, account, paths, since, now, limit, warn, stats)
    records, read, remaining = [], 0, TOTAL
    for client, region, bucket, key, size, etag, period in islice(files, limit):
        if remaining <= 0:
            stats["limit_reached"] = True
            warn("global", "The total log reading limit was reached.", FOCUS if days > 1 else NARROW)
            break
        allowance = min(EXPANDED, remaining)
        try:
            data = _download(client, account, bucket, key, size, etag, allowance)
        except PageError as exc:
            warn(region, f"Could not read a trail file ({exc.reason}).", LOG_ACCESS)
            continue
        except Exception:  # Streaming SDK errors may contain request IDs and private paths.
            remaining -= allowance
            warn(region, "A trail file was unreadable or incomplete.", NARROW)
            continue
        remaining -= len(data)
        if len(data) > allowance:
            stats["limit_reached"] = True
            warn(region, "A trail file exceeded the safe reading limit.", NARROW)
            continue
        try:
            for event in _events(data, account, region, since, now, warn):
                # A prior run could itself be logged. Limit this exception to
                # reported tool reads inside a recognized CloudTrail folder.
                params, agent = event.get("requestParameters"), event.get("userAgent")
                if (event.get("eventName") == "GetObject" and isinstance(agent, str)
                        and "QuantumCheck/" in agent and isinstance(params, dict)
                        and isinstance(params.get("key"), str)
                        and any(params.get("bucketName") == bucket_name
                                and params["key"].startswith(root)
                                for _, bucket_name, root in paths)):
                    warn(region, "Excluded reported QuantumCheck reads of CloudTrail files.",
                         "Keep reviews of log access separate from business transfers.")
                    continue
                records.append(event)
        except (ValueError, RecursionError, OverflowError):
            warn(region, "A trail file did not contain usable records.", NARROW)
            continue
        read += 1
        sampled.add(period)
    stats.update(days_sampled=len(sampled), events=len(records))
    if not read and not issues:
        warn("global", "No recent CloudTrail files were available.",
             "Check whether the selected account records S3 data events and where it delivers them.")
    return records, list(issues.values()), read
