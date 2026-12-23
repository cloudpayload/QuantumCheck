"""Small, explicit read-only AWS API boundary. No SDK required for offline use."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Issue:
    service: str
    region: str
    detail: str
    action: str


class PageError(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


# Deliberately closed, including for future callers. Never print AWS exception text,
# which can contain account IDs, object paths or identity information.
READS = frozenset({
    "list_functions", "describe_instances", "get_instance_profile",
    "get_caller_identity", "describe_regions", "list_buckets", "describe_trails",
    "list_objects_v2", "get_object", "get_event_selectors", "get_trail_status",
})


def safe_reason(error):
    response = getattr(error, "response", {})
    data = response.get("Error") if isinstance(response, dict) else None
    code = str(data.get("Code", "")) if isinstance(data, dict) else ""
    name = type(error).__name__
    if name == "NoRegionError" or code == "NoRegion":
        return "AWS region missing"
    if code in ("AccessDenied", "AccessDeniedException", "UnauthorizedOperation", "Forbidden", "403"):
        return "access denied"
    if (name == "TokenRetrievalError" and
            getattr(error, "kwargs", {}).get("error_msg") == "Token has expired and refresh failed"):
        return "AWS sign-in missing or expired"
    if name in ("CredentialRetrievalError", "TokenRetrievalError"):
        return "AWS could not load the selected login"
    if code in ("SignatureDoesNotMatch", "AuthFailure", "RequestExpired", "RequestTimeTooSkewed"):
        return "AWS could not validate the request signature or time"
    if code in ("ExpiredToken", "ExpiredTokenException", "InvalidClientTokenId", "InvalidAccessKeyId",
                "UnrecognizedClientException") or name in (
                    "NoCredentialsError", "UnauthorizedSSOTokenError", "SSOTokenLoadError",
                    "LoginRefreshRequired", "LoginTokenLoadError"):
        return "AWS sign-in missing or expired"
    if "Throttl" in code or code in ("SlowDown", "RequestLimitExceeded", "TooManyRequestsException"):
        return "AWS request limit reached"
    if name in ("EndpointConnectionError", "ConnectTimeoutError", "ReadTimeoutError",
                "ConnectionClosedError", "ProxyConnectionError", "SSLError"):
        return "could not connect to AWS"
    if code in ("NoSuchBucket", "NoSuchKey", "404"):
        return "log destination unavailable"
    return "AWS request unsuccessful"


def request(client, operation, **kwargs):
    if operation not in READS:
        raise PageError("operation outside this check")
    try:
        response = getattr(client, operation)(**kwargs)
    except PageError:
        raise
    except Exception as exc:
        raise PageError(safe_reason(exc)) from None
    if not isinstance(response, dict):
        raise PageError("unrecognized AWS response")
    return response


def pages(client, operation, **kwargs):
    """Bound account bucket discovery, retaining earlier pages on a partial failure."""
    if operation != "list_buckets":
        raise PageError("unsupported list operation")
    seen = set()
    for _ in range(100):
        page = request(client, operation, **kwargs)
        yield page
        token = page.get("ContinuationToken")
        if token is None:
            return
        if not isinstance(token, str) or not token.strip() or token in seen or len(token) > 8192:
            raise PageError("incomplete AWS list")
        seen.add(token)
        kwargs["ContinuationToken"] = token
    raise PageError("page limit reached")
