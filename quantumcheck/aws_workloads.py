"""Bounded Lambda and EC2 inventory for matching an S3 caller. Never serialize the inventory.

CloudTrail session names can be caller-selected. Even a corroborated match identifies
a likely workload, not the code, package or business process responsible for a call.
"""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import re

from .aws_common import Issue, PageError, request

MAX_REGIONS, MAX_PAGES, MAX_PROFILES = 40, 5, 64
_REGION = re.compile(r"[a-z]{2}-[a-z]+(?:-[a-z]+)*-[1-9][0-9]?")
_ACCOUNT = re.compile(r"[0-9]{12}")
_FUNCTION = re.compile(r"[A-Za-z0-9_-]{1,64}")
_INSTANCE = re.compile(r"i-(?:[0-9a-f]{8}|[0-9a-f]{17})")
_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9 ._+-]{0,63}")
_ROLE = re.compile(r"arn:aws:iam::([0-9]{12}):role/(?:[!-~]{1,510}/)?([a-zA-Z0-9_+=,.@-]{1,64})")
_PROFILE = re.compile(r"arn:aws:iam::([0-9]{12}):instance-profile/(?:[!-~]{1,510}/)?([a-zA-Z0-9_+=,.@-]{1,128})")
_SESSION = re.compile(r"arn:aws:sts::([0-9]{12}):assumed-role/([a-zA-Z0-9_+=,.@-]{1,64})/([a-zA-Z0-9_+=,.@-]{1,64})")
_STATES = ("pending", "running", "stopping", "stopped")
_UNKNOWN = (None, "unknown", "The request could not be linked to a specific Lambda function or EC2 server.")
_CONFLICT = (None, "unknown", "The caller details were incomplete or conflicted with the current workload inventory.")


def _match(pattern, value):
    return pattern.fullmatch(value) if isinstance(value, str) else None


def _owned(pattern, value, account):
    m = _match(pattern, value)
    return m if m and m[1] == account else None


class _Inventory(list):
    """The same role can appear in many regions. Index once for all sampled requests."""
    def __init__(self, rows, complete=True):
        super().__init__(rows)
        self.complete = complete
        self.by_role = defaultdict(list)
        self.denied_hosts = {}
        self.sessions = set()
        for i, row in enumerate(self):
            if not isinstance(row, dict) or row.get("type") not in ("Lambda", "EC2"):
                self.complete = False
                continue
            label = row.get("instance") if row["type"] == "EC2" else row.get("name")
            pattern = _INSTANCE if row["type"] == "EC2" else _FUNCTION
            if (not _match(pattern, label) or not _match(_REGION, row.get("region"))
                    or not isinstance(row.get("role"), str)):
                self.complete = False
                continue
            self.sessions.add(label)
            if row["role"]:
                self.by_role[row["role"]].append(i)


def _pages(client, service, account):
    if service == "lambda":
        operation, field, cursor = "list_functions", "Marker", "NextMarker"
        kwargs = {"MaxItems": 50}
    else:
        operation, field, cursor = "describe_instances", "NextToken", "NextToken"
        kwargs = {"MaxResults": 100, "Filters": [{"Name": "owner-id", "Values": [account]},
                  {"Name": "instance-state-name", "Values": list(_STATES)}]}
    seen = set()
    for _ in range(MAX_PAGES):
        response = request(client, operation, **kwargs)
        yield response
        token = response.get(cursor)
        if token is None:
            return
        if not isinstance(token, str) or not token.strip() or token in seen or len(token) > 8192:
            raise ValueError
        seen.add(token)
        kwargs[field] = token
    raise PageError("page limit reached")


def _records(page, service, account):
    if service == "lambda":
        functions = page.get("Functions")
        if not isinstance(functions, list) or len(functions) > 50:
            raise ValueError
        yield from functions
        return
    reservations = page.get("Reservations")
    if not isinstance(reservations, list) or len(reservations) > 100:
        raise ValueError
    count = 0
    for reservation in reservations:
        if (not isinstance(reservation, dict) or reservation.get("OwnerId", account) != account
                or not isinstance(reservation.get("Instances"), list)):
            raise ValueError
        count += len(reservation["Instances"])
        if count > 100:
            raise ValueError
        yield from reservation["Instances"]


def _label(tags):
    # Never use arbitrary tags, DNS names, instance IDs or addresses as app names.
    if not isinstance(tags, list):
        return ""
    names = [t.get("Value") for t in tags if isinstance(t, dict) and t.get("Key") == "Name"]
    if len(names) != 1 or not _match(_NAME, names[0]):
        return ""
    name = names[0].strip()
    if (sum(c.isdigit() for c in name) >= 12 or re.search(
            r"i-[0-9a-f]{8}|(?:[0-9]{1,3}\.){3}[0-9]{1,3}|(?:AKIA|ASIA)[A-Z0-9]{16}", name, re.I)):
        return ""
    return name


def _workload(obj, service, account, region):
    if not isinstance(obj, dict):
        raise ValueError
    if service == "lambda":
        name, role = obj.get("FunctionName"), obj.get("Role")
        arn = f"arn:aws:lambda:{region}:{account}:function:{name}"
        if (not _match(_FUNCTION, name) or obj.get("FunctionArn", arn) != arn
                or not _owned(_ROLE, role, account)):
            raise ValueError
        # ListFunctions can return sensitive configuration. Copy only the fields needed.
        row = dict(name=name, type="Lambda", region=region, role=role, instance="")
        return row, ""
    instance = obj.get("InstanceId")
    if not _match(_INSTANCE, instance):
        raise ValueError
    state = obj.get("State", {})
    if not isinstance(state, dict) or state.get("Name", "running") not in _STATES:
        raise ValueError
    profile = obj.get("IamInstanceProfile")
    if profile is not None and (not isinstance(profile, dict) or not _owned(_PROFILE, profile.get("Arn"), account)):
        raise ValueError
    row = dict(name=_label(obj.get("Tags")), type="EC2", region=region, role="", instance=instance)
    return row, profile["Arn"] if profile else ""


def _region_inventory(session, account, region):
    rows, problems = {}, []
    for service, action in (("lambda", "lambda:ListFunctions"), ("ec2", "ec2:DescribeInstances")):
        incomplete = False
        try:
            client = session.client(service, region_name=region)
            for page in _pages(client, service, account):
                for obj in _records(page, service, account):
                    try:
                        item = _workload(obj, service, account, region)
                    except ValueError:
                        incomplete = True
                        continue
                    key = (service, item[0]["instance"] or item[0]["name"])
                    if key in rows and rows[key] != item:
                        incomplete = True
                        rows[key] = None
                    else:
                        rows[key] = item
        except (PageError, ValueError):
            incomplete = True
        if incomplete:
            label = "Lambda" if service == "lambda" else "EC2"
            problems.append(Issue("AWS", region, f"Some {label} workloads could not be checked.",
                                  f"Check {action} access and compare the results with your inventory. "
                                  f"Discovery reads up to {MAX_PAGES} pages per service in each region."))
    return [pair for pair in rows.values() if pair is not None], problems


def _profile_role(client, arn, account):
    name = _owned(_PROFILE, arn, account)[2]
    profile = request(client, "get_instance_profile", InstanceProfileName=name).get("InstanceProfile")
    if (not isinstance(profile, dict) or profile.get("Arn") != arn or profile.get("InstanceProfileName", name) != name
            or not isinstance(profile.get("Roles"), list) or len(profile["Roles"]) != 1):
        raise ValueError
    role = profile["Roles"][0]
    if not isinstance(role, dict) or not _owned(_ROLE, role.get("Arn"), account):
        raise ValueError
    return role["Arn"]


def discover_workloads(session, account, regions):
    """Return small internal rows and sanitized coverage notices. Never fetch application code."""
    if (not _match(_ACCOUNT, account) or not isinstance(regions, (list, tuple))
            or any(not _match(_REGION, r) or r.startswith(("cn-", "us-gov-", "us-iso", "eu-iso",
                                                          "eusc-", "us-sec-")) for r in regions)):
        raise ValueError("Invalid workload discovery scope")
    selected = list(dict.fromkeys(regions))
    issues, inventory, profiles = [], [], defaultdict(list)
    if len(selected) > MAX_REGIONS:
        issues.append(Issue("AWS", "global", "Workload discovery reached its region limit.",
                            "Use --region to check the other regions separately."))
    with ThreadPoolExecutor(max_workers=4) as pool:
        for rows, problems in pool.map(lambda r: _region_inventory(session, account, r), selected[:MAX_REGIONS]):
            issues.extend(problems)
            for row, profile in rows:
                if not row["name"]:
                    row["name"] = f"Unnamed EC2 server {len(inventory) + 1}"
                inventory.append(row)
                if profile:
                    profiles[profile].append(row)
    denied = set()
    if profiles:
        unresolved = len(profiles) > MAX_PROFILES
        try:
            client = session.client("iam", region_name="us-east-1")
        except PageError:
            client = None
            unresolved = True
        if client is not None:
            for arn in sorted(profiles)[:MAX_PROFILES]:
                try:
                    role = _profile_role(client, arn, account)
                except (ValueError, PageError) as exc:
                    # A denied read cannot verify a role. Treat a malformed or
                    # contradictory response differently from missing permission.
                    if isinstance(exc, PageError) and exc.reason == "access denied":
                        denied.update((row["region"], row["instance"]) for row in profiles[arn])
                    unresolved = True
                    continue
                for row in profiles[arn]:
                    row["role"] = role
        if unresolved:
            issues.append(Issue("AWS", "global", "Some EC2 instance roles could not be verified.",
                                f"Check iam:GetInstanceProfile access for the attached profiles. "
                                f"Up to {MAX_PROFILES} distinct profiles are checked per run."))
    rows = _Inventory(inventory, complete=not issues)
    if denied:
        labels = Counter((r["region"], r["name"].casefold()) for r in rows if r["type"] == "EC2")
        for i, row in enumerate(rows):
            if ((row["region"], row["instance"]) in denied and not row["role"]
                    and not row["name"].startswith("Unnamed EC2 server ")
                    and labels[row["region"], row["name"].casefold()] == 1):
                arn = f'arn:aws:ec2:{row["region"]}:{account}:instance/{row["instance"]}'
                rows.denied_hosts[arn] = i
    return rows, issues


def _scope_matches(scope, row, account):
    """Require the actual credential recipient. A source ARN alone is insufficient."""
    if not isinstance(scope, dict) or scope.get("sourceAccount", account) != account:
        return False
    if row["type"] == "Lambda":
        expected = f"arn:aws:lambda:{row['region']}:{account}:function:{row['name']}"
        resource_type = "AWS::Lambda::Function"
    else:
        expected = f"arn:aws:ec2:{row['region']}:{account}:instance/{row['instance']}"
        resource_type = "AWS::EC2::Instance"
    return scope.get("issuerType", resource_type) == resource_type and scope.get("credentialsIssuedTo") == expected


def _host_hint(identity, inventory, account, issuer, role_name, tag):
    """A credential recipient can suggest a host, never the job or verified role."""
    scope = identity.get("inScopeOf")
    if not inventory.denied_hosts or not isinstance(scope, dict):
        return _UNKNOWN
    recipient = scope.get("credentialsIssuedTo")
    index = inventory.denied_hosts.get(recipient) if isinstance(recipient, str) else None
    if index is None:
        return _UNKNOWN
    row = inventory[index]
    principal = issuer.get("principalId")
    if (scope.get("issuerType") != "AWS::EC2::Instance" or not _scope_matches(scope, row, account)
            or tag != row["instance"] or identity.get("accountId") != account
            or issuer.get("type") != "Role" or issuer.get("accountId") != account
            or issuer.get("userName") != role_name or not isinstance(principal, str)
            or not re.fullmatch("[A-Za-z0-9]{1,128}", principal)
            or identity.get("principalId") != f"{principal}:{tag}"):
        return _CONFLICT
    return index, "medium", ("The CloudTrail credential recipient and session match this EC2 server. "
                             "AWS denied access to its instance profile. Confirm the role and job with the owner.")


def resolve_workload(identity, inventory, account):
    """Match a CloudTrail userIdentity to a possible host. Never return a caller identifier."""
    if (not _match(_ACCOUNT, account) or not isinstance(identity, dict) or identity.get("type") != "AssumedRole"
            or any(k in identity for k in ("invokedBy", "invokedByDelegate", "onBehalfOf"))
            or identity.get("accountId", account) != account):
        return _UNKNOWN
    context = identity.get("sessionContext")
    issuer = context.get("sessionIssuer") if isinstance(context, dict) else None
    if (not isinstance(issuer, dict) or issuer.get("type", "Role") != "Role" or "invokedBy" in issuer
            or issuer.get("accountId", account) != account):
        return _CONFLICT
    role = issuer.get("arn")
    parsed = _owned(_ROLE, role, account)
    if not parsed or issuer.get("userName", parsed[2]) != parsed[2]:
        return _CONFLICT
    session = _owned(_SESSION, identity.get("arn"), account)
    if "arn" in identity and (not session or session[2] != parsed[2]):
        return _CONFLICT
    if not session and identity.get("accountId") != account:
        return _CONFLICT
    tag = session[3] if session else ""
    if "principalId" in identity:
        principal = identity["principalId"]
        if (not isinstance(principal, str) or not tag or not principal.endswith(":" + tag)
                or principal.count(":") != 1 or principal.startswith(":")):
            return _CONFLICT
        if "principalId" in issuer and issuer["principalId"] != principal.split(":", 1)[0]:
            return _CONFLICT
    if not isinstance(inventory, (list, tuple)):
        return _UNKNOWN
    if not isinstance(inventory, _Inventory):
        inventory = _Inventory(inventory)
    candidates = inventory.by_role.get(role, [])
    if not candidates:
        return _host_hint(identity, inventory, account, issuer, parsed[2], tag)
    if "inScopeOf" in identity:
        candidates = [i for i in candidates if _scope_matches(identity["inScopeOf"], inventory[i], account)]
        if not candidates:
            return _CONFLICT
    if len(candidates) != 1:
        return None, "unknown", "Several workloads use this role. Ask IT which one made this request."
    i = candidates[0]
    row = inventory[i]
    if "ec2RoleDelivery" in context and row["type"] != "EC2":
        return _CONFLICT
    matched = tag == (row["instance"] if row["type"] == "EC2" else row["name"])
    if not matched and (tag in inventory.sessions or _match(_INSTANCE, tag)):
        return _CONFLICT
    if "inScopeOf" in identity:
        return i, "high", "The AWS credential recipient and execution role match this workload. Confirm the sending app."
    if not inventory.complete:
        return None, "unknown", "The inventory was incomplete. Ask IT to confirm the workload before changing it."
    if matched:
        return i, "high", "The role and session name match this workload. Confirm the sending app with its owner."
    return i, "medium", "Only one visible workload uses this role. Ask IT to confirm which app made the request."
