"""One account, existing S3 transfer evidence, likely workloads. No changes to AWS.

The public result is suitable for a *private* local report. It deliberately omits
raw events, caller identifiers, object paths, access keys and application settings.
"""
from collections import defaultdict
from dataclasses import asdict, replace
from datetime import datetime, timezone

from .aws_app_map import InputError, load_app_map, match_app
from .aws_common import Issue, PageError
from .aws_logging import audit_logging
from .aws_s3 import bucket_list, transfers
from .aws_session import ACCOUNT, SetupError, _scope, signed_in, valid_region, verify_identity
from .aws_trails import LOOKBACK_DAYS, MAX_FILES, sample_logs
from .aws_workloads import _CONFLICT, discover_workloads, resolve_workload
from .engine import time_utc


def _issues(rows):
    """Collapse repeated messages from regional checks, preserving their scope."""
    locations = defaultdict(list)
    for row in dict.fromkeys(rows):
        locations[replace(row, region="")].append(row.region)
    return [asdict(replace(row, region=", ".join(regions))) for row, regions in locations.items()]


def _counts():
    return {"hybrid": 0, "classical": 0, "unknown": 0}


def _application(row, mapped=False):
    return dict(name=row["name"], type="Owner map" if mapped else row["type"],
                region=row.get("region", ""), confidence="mapped" if mapped else "none",
                priority=row.get("priority", "normal"), owner=row.get("owner", "IT provider"),
                counts=_counts(), routes={}, failed_completions=0)


def _route(routes, bucket, direction, method, stamp):
    key = bucket, direction, method
    row = routes.setdefault(key, dict(bucket=bucket, direction=direction, method=method,
                                     requests=0, latest=""))
    row["requests"] += 1
    row["latest"] = max(row["latest"], time_utc(stamp).isoformat(timespec="seconds").replace("+00:00", "Z"))


def _summarize(observed, buckets, inventory, mapping, account, failure_sources=()):
    """Every observed request enters one route, even when no owner can be inferred."""
    apps = [_application(row) for row in inventory]
    mapped = {row["name"]: _application(row, True) for row in mapping}
    aliases, unmatched = set(), {}
    totals, upload, download = _counts(), _counts(), _counts()

    def application(bucket, identity, *, completion=False):
        resolved = resolve_workload(identity, inventory, account)
        # A role in the owner's map must not override contradictory sender
        # evidence when deciding who should investigate a failed completion.
        if completion and resolved == _CONFLICT:
            return None
        index, confidence, _ = resolved
        owner = match_app(identity, bucket, mapping, account)
        if owner is not None:
            if confidence == "high":
                aliases.add(index)
            return mapped[mapping[owner]["name"]]
        if confidence == "high":
            apps[index]["confidence"] = "high"
            return apps[index]
        # A tentative host cannot identify an application on its own.
        if not completion and index is not None and confidence == "medium" and apps[index]["confidence"] == "none":
            apps[index]["confidence"] = "medium"
        return None

    for bucket, direction, method, identity, stamp in observed:
        totals[method] += 1
        (upload if direction == "upload" else download)[method] += 1
        buckets[bucket]["counts"][method] += 1
        item = application(bucket, identity)
        if item is None:
            _route(unmatched, bucket, direction, method, stamp)
            continue
        item["counts"][method] += 1
        _route(item["routes"], bucket, direction, method, stamp)
    # A completion can fail even when the log contains no matching part.
    # Use that event's own sender. Never borrow a sender from another request.
    unmatched_failures = 0
    for bucket, identity in failure_sources:
        item = application(bucket, identity, completion=True)
        if item is None:
            unmatched_failures += 1
        else:
            item["failed_completions"] += 1
    rows = [row for i, row in enumerate(apps)
            if i not in aliases or row["routes"] or row["failed_completions"]]
    rows.extend(mapped.values())
    for row in rows:
        row["routes"] = [row["routes"][k] for k in sorted(row["routes"])]
    rows.sort(key=lambda r: (not r["counts"]["classical"], r["priority"] != "high",
                             not r["counts"]["unknown"], r["name"].casefold(), r["region"]))
    return dict(applications=rows, unmatched=[unmatched[k] for k in sorted(unmatched)],
                counts=totals, upload_counts=upload, download_counts=download,
                unmatched_failures=unmatched_failures)


def assess(*, profile=None, regions=None, expected=None, demo=False, days=7, max_files=MAX_FILES,
           app_map=None, login_only=False, session=None, now=None):
    """Run local validation and verify identity before regional or resource reads.

    session is an injectable SDK-like session for offline tests. The demo never
    reads local credentials, selects a live account or instantiates an SDK.
    """
    if type(days) is not int or days not in LOOKBACK_DAYS:
        raise SetupError("Choose 1, 7 or 30 days.")
    if type(max_files) is not int or not 1 <= max_files <= MAX_FILES:
        raise SetupError(f"Choose a file limit from 1 to {MAX_FILES}.")
    if regions is not None and (not isinstance(regions, (tuple, list))
                                or not all(valid_region(x) for x in regions)):
        raise SetupError("Choose a commercial AWS region, for example --region us-east-2.")
    if expected is not None and (not isinstance(expected, str) or not ACCOUNT.fullmatch(expected)):
        raise SetupError("Supply the 12-digit account number for --expect-account.")
    if profile is not None and (not isinstance(profile, str) or not profile.strip() or not profile.isprintable()):
        raise SetupError("Choose a valid AWS profile with --profile NAME.")
    if demo and (session is not None or profile is not None or regions or expected or login_only or app_map is not None):
        raise SetupError("Use --demo alone, without live account options or an application map.")
    if login_only and app_map is not None:
        raise SetupError("Remove --app-map when checking sign-in only.")
    if now is None:
        now = datetime.now(timezone.utc)
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise SetupError("Supply a date and time with a time zone.")
    now = now.astimezone(timezone.utc)
    if demo:
        from .aws_demo import DemoSession
        session = DemoSession(now)
    login = (verify_identity(session, regions, expected) if session is not None
             else signed_in(profile, regions, expected))
    report = dict(account="Fictional" if demo else "Ending in " + login.account[-4:], demo=demo,
                  as_of=now.isoformat(timespec="seconds").replace("+00:00", "Z"), regions=[login.home])
    if login_only:
        return report
    try:
        mapping = load_app_map(app_map, login.account) if app_map is not None else []
    except InputError as exc:
        raise SetupError(str(exc)) from None
    session = login.session
    account, selected, selection, issues = _scope(login)
    try:
        buckets, notices = bucket_list(session.client("s3", region_name=selected[0]), selected)
        issues.extend(notices)
    except PageError as exc:
        issues.append(Issue("S3", "global", f"Could not list buckets ({exc.reason}).",
                            "Check s3:ListAllMyBuckets access and the selected account."))
        buckets = {}

    stats = dict(days_sampled=0, files_listed=0, lists=0, events=0, limit_reached=False)
    events, files, logging = [], 0, {}
    if buckets:
        logging, notices = audit_logging(session, account, buckets)
        issues.extend(notices)
        events, notices, files = sample_logs(session, account, sorted(set(buckets.values())), now,
                                             days=days, max_files=max_files, stats=stats)
        issues.extend(notices)
    failure_sources = []
    observed, failed = transfers(events, buckets, account, issues, failure_sources=failure_sources)
    inventory, notices = discover_workloads(session, account, selected)
    issues.extend(notices)
    if selection == "fallback":
        inventory.complete = False
    rows = {name: dict(name=name, region=buckets[name], counts=_counts(), logging=logging[name])
            for name in sorted(buckets)}
    report.update(_summarize(observed, rows, inventory, mapping, account, failure_sources))
    report.update(regions=selected, region_scope=selection, buckets=list(rows.values()),
                  inventory_limited=not inventory.complete, issues=_issues(issues),
                  log_sample=dict(days=days, files=files, requests=len(observed),
                                  file_limit=max_files, **stats), failed_completions=failed)
    return report
