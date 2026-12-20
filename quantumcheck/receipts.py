"""Project one successful, low-level Boto3 S3 call into a local receipt.

Pass the original request arguments and the parsed result from that same call.
This helper never sends requests, reads a body, or writes a log. Keep receipts
private. They include object names, request IDs and multipart identifiers.
"""

from collections.abc import Mapping


_OPERATIONS = ("PutObject", "CreateMultipartUpload", "UploadPart", "CompleteMultipartUpload")


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing or invalid text field")
    return value


def _mapping(value):
    if not isinstance(value, Mapping):
        raise ValueError("Missing or invalid SDK structure")
    return value


def _part(value):
    if type(value) is not int or not 1 <= value <= 10_000:
        raise ValueError("Part number must be an integer from 1 to 10000")
    return value


def _manifest(params):
    parts = _mapping(params.get("MultipartUpload")).get("Parts")
    if not isinstance(parts, (list, tuple)) or not 1 <= len(parts) <= 10_000:
        raise ValueError("Missing or invalid completion manifest")
    result = []
    for item in parts:
        number = _part(_mapping(item).get("PartNumber"))
        if result and number <= result[-1][0]:
            raise ValueError("Part numbers must be strictly increasing")
        result.append([number, _text(item.get("ETag"))])
    return result


def from_response(run: str, operation: str, params: Mapping, response: Mapping) -> dict:
    """Return a JSON-ready receipt, raising ValueError on insufficient evidence.

    Capture each operation separately. A final success can hide SDK retries,
    so callers must handle a positive retry count as unresolved evidence.
    Retain failures and rejected calls separately for review.
    """
    if _text(operation) not in _OPERATIONS:
        raise ValueError("Unsupported S3 operation")
    params = _mapping(params)
    response = _mapping(response)
    if "Error" in response or "Errors" in response:
        raise ValueError("SDK response contains an error")
    metadata = _mapping(response.get("ResponseMetadata"))
    status = metadata.get("HTTPStatusCode")
    if type(status) is not int or status != 200:
        raise ValueError("Expected a successful S3 response")
    request_id = _text(metadata.get("RequestId"))
    for name, value in _mapping(metadata.get("HTTPHeaders", {})).items():
        if _text(name).lower() == "x-amz-request-id" and value != request_id:
            raise ValueError("Request IDs disagree")
    retries = metadata.get("RetryAttempts")
    if type(retries) is not int or retries < 0:
        raise ValueError("Missing or invalid retry count")
    receipt = {
        "run": _text(run),
        "op": operation,
        "bucket": _text(params.get("Bucket")),
        "key": _text(params.get("Key")),
        "request": request_id,
        "retries": retries,
    }
    for name in ("Bucket", "Key"):
        if name in response and response[name] != params[name]:
            raise ValueError("SDK response and request disagree on destination")
    if operation == "CreateMultipartUpload":
        receipt["upload"] = _text(response.get("UploadId"))
        return receipt
    etag = _text(response.get("ETag"))
    if operation == "PutObject":
        return receipt
    receipt["upload"] = _text(params.get("UploadId"))
    if operation == "UploadPart":
        receipt["part"] = _part(params.get("PartNumber"))
        receipt["etag"] = etag
    else:
        receipt["parts"] = _manifest(params)
    return receipt
