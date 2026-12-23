"""Current CloudTrail settings for direct S3 transfers, separate from sampled evidence."""
import re
from collections import defaultdict

from .aws_common import Issue, PageError, request

MAX_REGIONS, MAX_TRAILS = 40, 40
_REGION = re.compile(r"[a-z]{2}-[a-z]+(?:-[a-z]+)*-[1-9][0-9]?")
_TRAIL = re.compile(rf"arn:aws:cloudtrail:({_REGION.pattern}):([0-9]{{12}}):trail/[A-Za-z0-9_.-]+")
_OPERATIONS = ("PutObject", "UploadPart", "GetObject")
_NONE, _SOME, _ALL = 0, 1, 2
_OPS = {"Equals", "StartsWith", "EndsWith", "NotEquals", "NotStartsWith", "NotEndsWith"}
_OBJECT = "AWS::S3::Object"
_CHECK = "Ask IT to verify the active CloudTrail rules for S3 uploads, upload parts and downloads."
_COST = "Ask IT to review costs before enabling S3 data events for the files that matter."
_ACCESS = "Ask IT for read access to the trail status and event rules, or request a copy of those settings."
_RETRY = "Retry the check. If it still fails, ask IT to review the trail settings."


def _commercial_region(region):
    return (isinstance(region, str) and _REGION.fullmatch(region) and
            not region.startswith(("cn-", "us-gov-", "us-iso", "eu-iso", "us-sec-", "eusc-")))


def _values(values):
    if not isinstance(values, list) or not values or not all(isinstance(v, str) and v for v in values):
        raise ValueError
    return values


def _basic(rule, root, operation):
    mode = rule.get("ReadWriteType", "All")
    if not rule or mode not in ("All", "ReadOnly", "WriteOnly"):
        raise ValueError
    if mode != "All" and (operation == "GetObject") != (mode == "ReadOnly"):
        return _NONE
    result = _NONE
    resources = rule.get("DataResources", [])
    if not isinstance(resources, list) or not rule.keys() & {
            "ReadWriteType", "DataResources", "IncludeManagementEvents"}:
        raise ValueError
    for resource in resources:
        if not isinstance(resource, dict) or resource.get("Type") not in (
                _OBJECT, "AWS::DynamoDB::Table", "AWS::Lambda::Function"):
            raise ValueError
        if resource["Type"] != _OBJECT:
            continue
        for value in _values(resource.get("Values")):
            # AWS documents a service prefix for the whole account and a
            # trailing slash for a whole bucket. Never infer a wildcard.
            # https://docs.aws.amazon.com/awscloudtrail/latest/APIReference/API_DataResource.html
            if value in ("arn:aws:s3", root):
                return _ALL
            if not value.startswith("arn:aws:s3:::") or "/" not in value:
                raise ValueError
            if value.startswith(root):
                result = _SOME
    return result


def _match(field, target, op, value):
    """For ARNs, target is the bucket root ending in /, with an unspecified object key."""
    if field == "resources.ARN":
        if op == "StartsWith" and target.startswith(value):
            return _ALL
        if op == "EndsWith" or (value.startswith(target) and value != target):
            return _SOME
        return _NONE
    if field in ("userIdentity.arn", "sessionCredentialFromConsole"):
        return _SOME  # The caller is unknown. Never infer coverage for every user.
    match = {"StartsWith": str.startswith, "Equals": str.__eq__, "EndsWith": str.endswith}
    return _ALL if match[op](target, value) else _NONE


def _field_scope(condition, target):
    # CloudTrail ORs positive operators, ANDs exclusions and requires both groups.
    # https://docs.aws.amazon.com/awscloudtrail/latest/userguide/filtering-data-events.html
    field = condition["Field"]
    operators = condition.keys() - {"Field"}
    if not operators or operators - _OPS:
        raise ValueError
    if field in ("readOnly", "eventCategory", "resources.type") and operators != {"Equals"}:
        raise ValueError
    if field == "readOnly" and condition["Equals"] not in (["true"], ["false"]):
        raise ValueError
    if field == "eventCategory" and condition["Equals"] not in (["Data"], ["Management"], ["NetworkActivity"]):
        raise ValueError
    include, exclude = [], []
    for op in operators:
        matches = exclude if op.startswith("Not") else include
        for value in _values(condition[op]):
            matches.append(_match(field, target, op.removeprefix("Not"), value))
    # Overlapping filters for individual keys may even cancel each other. A
    # restricted rule only establishes a filter, never proof of a matching event.
    return min(max(include, default=_ALL), _ALL - max(exclude, default=_NONE))


def _advanced(rule, root, operation):
    fields = rule.get("FieldSelectors")
    if not isinstance(fields, list) or not fields:
        raise ValueError
    conditions = {}
    for item in fields:
        if not isinstance(item, dict) or not isinstance(item.get("Field"), str) or item["Field"] in conditions:
            raise ValueError
        conditions[item["Field"]] = item
    category = conditions.get("eventCategory")
    if not category:
        raise ValueError
    if not _field_scope(category, "Data"):
        return _NONE
    if "resources.type" not in conditions:
        raise ValueError
    targets = {"eventCategory": "Data", "resources.type": _OBJECT,
               "eventSource": "s3.amazonaws.com", "eventName": operation,
               "readOnly": "true" if operation == "GetObject" else "false",
               "eventType": "AwsApiCall", "resources.ARN": root,
               "userIdentity.arn": None, "sessionCredentialFromConsole": None}
    scope = _ALL
    for field, condition in conditions.items():
        if field not in targets:
            raise ValueError
        scope = min(scope, _field_scope(condition, targets[field]))
    return scope


def _coverage(rules, bucket):
    """Combine active trails and selectors per operation without adding partial scopes."""
    root = f"arn:aws:s3:::{bucket}/"
    covered = {name: _NONE for name in _OPERATIONS}
    for evaluator, rule in rules:
        for name in _OPERATIONS:
            covered[name] = max(covered[name], evaluator(rule, root, name))
    return covered


def _load(session, arn, home):
    client = session.client("cloudtrail", region_name=home)
    status = request(client, "get_trail_status", Name=arn)
    if status.get("IsLogging") is False:
        return [], True, None
    if status.get("IsLogging") is not True:
        raise ValueError
    if status.get("LatestDeliveryError"):
        return [], False, ("CloudTrail reported trouble sending logs to storage.",
                           "Ask IT to check the trail destination and confirm a recent log arrived.")
    response = request(client, "get_event_selectors", TrailName=arn)
    basic = response.get("EventSelectors", [])
    advanced = response.get("AdvancedEventSelectors", [])
    if (response.get("TrailARN", arn) != arn or not isinstance(basic, list)
            or not isinstance(advanced, list) or bool(basic) == bool(advanced)):
        raise ValueError
    evaluator = _basic if basic else _advanced
    if any(not isinstance(rule, dict) for rule in (basic or advanced)):
        raise ValueError
    return [(evaluator, rule) for rule in (basic or advanced)], False, None


def _trail(session, account, region, item, cache):
    if not isinstance(item, dict) or not isinstance(item.get("TrailARN"), str):
        raise ValueError
    if item.get("IsOrganizationTrail") is True:
        return [], False, ("An organization trail needs a separate check.",
                           "Ask your central AWS team to confirm S3 data event coverage for this bucket.")
    arn = item["TrailARN"]
    match = _TRAIL.fullmatch(arn)
    if (not match or not _commercial_region(match[1]) or match[2] != account or item.get("HomeRegion") != match[1]
            or item.get("IsOrganizationTrail") is not False):
        raise ValueError
    home = match[1]
    if home != region:
        if item.get("IsMultiRegionTrail") is False:
            return [], False, None
        if item.get("IsMultiRegionTrail") is not True:
            raise ValueError
    if arn not in cache:
        if len(cache) >= MAX_TRAILS:
            return [], False, ("The trail settings check reached its limit.", _CHECK)
        try:
            cache[arn] = _load(session, arn, home)
        except PageError as exc:
            action = _ACCESS if exc.reason == "access denied" else _RETRY
            cache[arn] = ([], False, (f"Could not verify the trail status or rules ({exc.reason}).", action))
        except ValueError:
            cache[arn] = ([], False, ("CloudTrail returned incomplete status or logging rules.", _CHECK))
    return cache[arn]


def _result(covered, problem, paused, trails):
    if all(v == _ALL for v in covered.values()):
        return dict(state="enabled", reason="Active CloudTrail rules include uploads, upload parts and downloads.",
                    action="Match a recent transfer to its log entry to verify the connection.")
    if problem:
        return dict(state="unknown", reason=problem[0], action=problem[1])
    if any(covered.values()):
        labels = {"PutObject": "uploads", "UploadPart": "upload parts", "GetObject": "downloads"}
        incomplete = [labels[k] for k, v in covered.items() if v != _ALL]
        detail = "uploads, upload parts and downloads" if len(incomplete) == 3 else " and ".join(incomplete)
        return dict(state="partial",
                    reason=f"CloudTrail rules restrict or omit {detail}.",
                    action="Check which files and users the rules include. Review costs before expanding logging.")
    if not trails:
        reason = "No CloudTrail trail was found in this region."
    elif paused:
        reason = "A trail is stopped and no active trail covers these S3 transfers."
    else:
        reason = "No active CloudTrail rule includes these S3 uploads or downloads."
    return dict(state="disabled", reason=reason, action=_COST)


def audit_logging(session, account, buckets):
    """Inspect trails in bucket regions only. Return current configuration, never historical proof."""
    if (not isinstance(account, str) or not re.fullmatch(r"[0-9]{12}", account)
            or not all(_commercial_region(region) for region in buckets.values())):
        raise ValueError("Invalid trail scope")
    groups = defaultdict(list)
    for bucket, region in buckets.items():
        groups[region].append(bucket)
    cache, results, issues = {}, {}, {}
    visible, multi_region = {}, set()

    def note(region, problem):
        issues[region, problem] = Issue("S3", region, *problem)
        return problem

    for i, (region, names) in enumerate(sorted(groups.items())):
        rules, paused, problem, trails = [], False, None, []
        if i >= MAX_REGIONS:
            problem = note("global", ("The regional logging check reached its limit.", _CHECK))
        else:
            try:
                client = session.client("cloudtrail", region_name=region)
                trails = request(client, "describe_trails", includeShadowTrails=True).get("trailList")
                if not isinstance(trails, list):
                    raise ValueError
                visible[region] = set()
                for trail in trails:
                    extra, stopped, warning = _trail(session, account, region, trail, cache)
                    if trail["TrailARN"] in cache:
                        visible[region].add(trail["TrailARN"])
                        if trail.get("IsMultiRegionTrail") is True and not stopped:
                            multi_region.add(trail["TrailARN"])
                    rules.extend(extra)
                    paused |= stopped
                    if warning:
                        problem = note(region, warning)
            except PageError as exc:
                action = _ACCESS if exc.reason == "access denied" else _RETRY
                problem = note(region, (f"Could not list CloudTrail trails ({exc.reason}).", action))
            except ValueError:
                problem = note(region, ("Some CloudTrail settings could not be verified.", _CHECK))
        for bucket in names:
            try:
                results[bucket] = _result(_coverage(rules, bucket), problem, paused, trails)
            except ValueError:
                reason, action = note(region, ("A CloudTrail filter could not be interpreted safely.", _CHECK))
                results[bucket] = dict(state="unknown", reason=reason, action=action)
    # A missing shadow can reflect a delayed or incomplete regional listing. Never
    # assume the home region's rules apply there, or conclude that logging is off.
    for region, arns in visible.items():
        if multi_region - arns:
            reason, action = note(region, ("A multi-region trail was missing from the regional list.",
                                           "Recheck the regional trail list with IT before changing logging."))
            for bucket in groups[region]:
                if results[bucket]["state"] in ("partial", "disabled"):
                    results[bucket] = dict(state="unknown", reason=reason, action=action)
    return results, list(issues.values())
