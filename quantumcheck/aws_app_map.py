"""Optional owner-supplied labels for known S3 callers. No network access.

A map is a statement by the owner, not evidence that only one app uses a role.
Keep the internal principal and bucket columns out of exported application data.
"""
import csv
import io
from pathlib import Path
import re
import unicodedata

class InputError(ValueError):
    """Sanitized local application map validation error."""


_HEADER = ["application", "owner", "priority", "principal", "bucket"]
_MAX_BYTES = 256 * 1024
_MAX_ROWS = 200
_ACCOUNT = re.compile(r"[0-9]{12}")
_BUCKET = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
# Limit the supported subset to ordinary IAM names and path components.
_IAM = re.compile(r"arn:aws:iam::([0-9]{12}):(user|role)/"
                  r"(?:[A-Za-z0-9_+=,.@-]+/)*([A-Za-z0-9_+=,.@-]{1,64})")
_SESSION = re.compile(r"arn:aws:sts::([0-9]{12}):assumed-role/"
                      r"([A-Za-z0-9_+=,.@-]{1,64})/[A-Za-z0-9_+=,.@-]{1,64}")
_SECRET = re.compile(r"(?:AKIA|ASIA|ABIA|ACCA|A3T[A-Z0-9])[A-Z0-9]{16}|"
                     r"(?:gh[pousr]|github_pat|sk_live|sk_test)_|eyJ[A-Za-z0-9_-]{8,}\.|"
                     r"[A-Za-z0-9_+-]{32,}|(?:password|private.key|secret.key|session.token)\b",
                     re.IGNORECASE)


def _label(value):
    # Permit real names, including accents, but reject formulas, addresses,
    # embedded controls and common credential or account-number formats.
    if len(value) > 80:
        return False
    value = unicodedata.normalize("NFKC", value)
    return (0 < len(value) <= 80 and value[0].isalnum() and any(c.isalpha() for c in value)
            and all(c.isalnum() or c in " &.,_()'+-’" or unicodedata.category(c) in ("Mn", "Mc")
                    for c in value)
            and sum(c.isdigit() for c in value) < 12 and not _SECRET.search(value))


def _principal(value, account, kind=None):
    if not isinstance(value, str) or len(value) > 620:
        return False
    match = _IAM.fullmatch(value)
    return bool(match and match[1] == account and kind in (None, match[2])
                and not any(part in (".", "..") for part in value.split("/")))


def _bucket(value):
    return (isinstance(value, str) and _BUCKET.fullmatch(value) and ".." not in value
            and not re.fullmatch(r"[0-9.]+", value)
            and not value.endswith(("-s3alias", "--ol-s3", "--x-s3", "--table-s3", ".mrap")))


def _read(path):
    try:
        source = Path(path)
        if source.is_symlink() or not source.is_file():
            raise ValueError
        with source.open("rb") as src:
            raw = src.read(_MAX_BYTES + 1)
        if len(raw) <= _MAX_BYTES:
            return raw.decode("utf-8-sig")
    except (OSError, TypeError, ValueError):
        pass
    raise InputError("Choose a local UTF-8 application CSV file of at most 256 KiB.") from None


def load_app_map(path, account):
    """Validate a small local map against the account verified by STS."""
    if not isinstance(account, str) or not _ACCOUNT.fullmatch(account):
        raise InputError("Verify the signed-in AWS account before using an application map.")
    reader = csv.reader(io.StringIO(_read(path), newline=""), strict=True)
    mapping, scopes, labels = [], {}, {}
    try:
        if next(reader, None) != _HEADER:
            raise InputError("Use the CSV header application,owner,priority,principal,bucket.")
        for pos, fields in enumerate(reader, 2):
            if pos > _MAX_ROWS + 1:
                raise InputError("Use at most 200 application map rows.")
            if len(fields) != 5 or any(not f.isprintable() for f in fields):
                raise InputError(f"Use five single-line fields on application map row {pos}.")
            name, owner, priority, principal, bucket = [v.strip() for v in fields]
            if not _label(name) or not _label(owner):
                raise InputError(f"Use short application and owner labels on row {pos}. "
                                 "Leave out private identifiers, credentials and addresses.")
            if priority not in ("normal", "high"):
                raise InputError(f"Choose normal or high priority on application map row {pos}.")
            if not _principal(principal, account):
                raise InputError(f"Use an IAM role or user ARN in the verified account on row {pos}.")
            if bucket and not _bucket(bucket):
                raise InputError(f"Use a single bucket name or leave the last column empty on row {pos}.")
            seen = scopes.setdefault(principal, set())
            if seen and (not bucket or "" in seen or bucket in seen):
                raise InputError(f"Overlapping application assignments on row {pos}. "
                                 "Use one application per principal and bucket.")
            seen.add(bucket)
            key = unicodedata.normalize("NFKC", name).casefold()
            if labels.setdefault(key, (name, owner, priority)) != (name, owner, priority):
                raise InputError(f"Use a consistent name, owner and priority for the application on row {pos}.")
            mapping.append(dict(name=name, owner=owner, priority=priority, principal=principal, bucket=bucket))
    except csv.Error:
        raise InputError("Check the CSV formatting in the application map.") from None
    if not mapping:
        raise InputError("Add at least one application to the map.")
    return mapping


def _caller(identity, account):
    if (not isinstance(identity, dict) or "invokedBy" in identity
            or identity.get("accountId", account) != account):
        return None
    context = identity.get("sessionContext", {})
    if not isinstance(context, dict):
        return None
    if identity.get("type") == "IAMUser" and "sessionIssuer" not in context:
        user = identity.get("arn")
        return user if _principal(user, account, "user") else None
    if identity.get("type") != "AssumedRole":
        return None
    issuer = context.get("sessionIssuer")
    if (not isinstance(issuer, dict) or issuer.get("type", "Role") != "Role"
            or issuer.get("accountId", account) != account or "invokedBy" in issuer):
        return None
    role = issuer.get("arn")
    if not _principal(role, account, "role"):
        return None
    if "arn" in identity:
        value = identity["arn"]
        session = _SESSION.fullmatch(value) if isinstance(value, str) else None
        if not session or session[1] != account or session[2] != role.rsplit("/", 1)[-1]:
            return None
    return role


def match_app(identity, bucket, mapping, account):
    """Return an exact map index or None. Session names and user agents never select a row."""
    if not mapping or not _bucket(bucket) or not isinstance(account, str) or not _ACCOUNT.fullmatch(account):
        return None
    principal = _caller(identity, account)
    if principal is None:
        return None
    found = None
    for pos, row in enumerate(mapping):
        if row["principal"] == principal and row["bucket"] in ("", bucket):
            if found is not None:
                return None
            found = pos
    return found
