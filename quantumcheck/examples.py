"""Fictional, deterministic schedules, object facts, receipts and CloudTrail-shaped records.

Nothing here came from a real account. Each run has its own dated key and its own
one-hour window, the way a nightly archive job would.
"""
from copy import deepcopy
from datetime import date, timedelta

from .engine import PUT, START, PART, END
from .receipts import from_response

HYB = {"tlsVersion": "TLSv1.3", "keyExchange": "X25519MLKEM768"}
OLD = {"tlsVersion": "TLSv1.3", "keyExchange": "x25519"}
ACCOUNT = "000000000000"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/ExampleUploader"
FIRST_NIGHT = date(2026, 12, 10)


def build(count=1, parts=()):
    """Return a complete, consistent bundle for `count` nightly runs."""
    scope = dict(direct=True, same_scope=True, separate_custody=True, settled=True,
                 export_reviewed=True)
    plan, objects, receipts, logs = [], [], [], []

    def emit(job, op, number=None):
        i = len(logs) + 1
        rid = f"synthetic-{i:03d}"
        metadata = dict(HTTPStatusCode=200, RequestId=rid, RetryAttempts=0)
        args = dict(Bucket=job["bucket"], Key=job["key"])
        response = dict(ResponseMetadata=metadata)
        params = dict(bucketName=job["bucket"], key=job["key"])
        uid = "upload-" + job["run"]
        if op == START:
            response["UploadId"] = uid
        else:
            response["ETag"] = f'"example-{number or 0}"'
        if op in (PART, END):
            args["UploadId"] = params["uploadId"] = uid
        if op == PART:
            args["PartNumber"] = number
            params["partNumber"] = str(number)
        if op == END:
            args["MultipartUpload"] = {"Parts": [
                {"PartNumber": p, "ETag": f'"example-{p}"'} for p in parts]}
        receipts.append(from_response(job["run"], op, args, response))
        # The session name changes on every run. The role behind it does not.
        identity = dict(
            type="AssumedRole",
            arn=f"arn:aws:sts::{ACCOUNT}:assumed-role/ExampleUploader/session-{job['run']}",
            sessionContext=dict(sessionIssuer=dict(type="Role", arn=ROLE)))
        logs.append(dict(
            eventID=f"evt-{i:03d}", requestID=rid, eventSource="s3.amazonaws.com",
            eventCategory="Data", eventType="AwsApiCall", eventName=op, readOnly=False,
            userIdentity=identity, eventTime=job["start"][:11] + "02:10:00Z",
            recipientAccountId=job["account"], awsRegion=job["region"],
            requestParameters=params, tlsDetails=HYB.copy()))

    for n in range(1, count + 1):
        night = (FIRST_NIGHT + timedelta(days=n - 1)).isoformat()
        job = dict(run=f"job-{n}", account=ACCOUNT, region="us-east-1", principal=ROLE,
                   bucket="example-bucket", key=f"archive/{night}.bin",
                   start=f"{night}T02:00:00Z", end=f"{night}T03:00:00Z")
        plan.append(job)
        # What S3 reports for the finished object. Zero parts means a single PutObject.
        objects.append(dict(run=job["run"], parts=len(parts), modified=f"{night}T02:10:00Z"))
        if not parts:
            emit(job, PUT)
        else:
            emit(job, START)
            for part in parts:
                emit(job, PART, part)
            emit(job, END)
    return dict(scope=scope, plan=plan, objects=objects, receipts=receipts, logs=logs)


def read_event(bundle, tls_details, name="GetObject", minute="40"):
    """Return a read of the first run's object, for example a restore test."""
    e = deepcopy(bundle["logs"][0])
    e.update(eventID=f"read-{name}-{minute}", requestID=f"read-{name}-{minute}", eventName=name,
             readOnly=True, tlsDetails=dict(tls_details),
             eventTime=e["eventTime"][:14] + f"{minute}:00Z")
    e["requestParameters"] = dict(bucketName=e["requestParameters"]["bucketName"],
                                  key=e["requestParameters"]["key"])
    return e


def cases():
    """Return every shipped case. C cases upload one object per run. M cases are multipart."""
    c = {f"C{i:02d}": build(8) for i in range(1, 13)}
    c["C01"] = build(10)
    c["C01"]["logs"][8]["tlsDetails"] = OLD.copy()
    del c["C01"]["logs"][9]["tlsDetails"]
    c["C02"] = build(10)
    # Ten runs were due. The export holds events for eight of them.
    c["C03"] = build(10)
    del c["C03"]["logs"][8:]
    # C04 is the clean case with eight runs.
    # C05: run seven's key was written twice and run eight's key never. Eight events, all hybrid.
    b = c["C05"]
    seventh = b["plan"][6]
    b["logs"][7]["requestParameters"]["key"] = seventh["key"]
    b["logs"][7]["eventTime"] = seventh["start"][:11] + "02:20:00Z"
    b["receipts"][7].update(run="job-7", key=seventh["key"])
    b["objects"][6]["modified"] = seventh["start"][:11] + "02:20:00Z"
    del b["objects"][7]
    # C06: two receipts carry the same request ID. The cloud record is complete.
    c["C06"]["receipts"][7]["request"] = "synthetic-007"
    c["C07"]["scope"]["direct"] = False
    c["C08"]["scope"]["same_scope"] = False
    del c["C09"]["logs"][7]["tlsDetails"]
    c["C10"]["logs"][6]["tlsDetails"] = OLD.copy()
    c["C10"]["logs"].pop()
    c["C11"]["plan"] = []
    c["C11"]["objects"] = []
    c["C11"]["receipts"] = []
    # C12: the same request appears under two different event IDs.
    c["C12"]["logs"].append(dict(c["C12"]["logs"][-1], eventID="other"))

    for i in range(1, 12):
        c[f"M{i:02d}"] = build(parts=range(1, 33))
    # The start event is at index zero. Index 17 is the event for part 17.
    del c["M02"]["logs"][17]
    c["M03"]["logs"][17]["tlsDetails"] = OLD.copy()
    del c["M04"]["receipts"][17]
    c["M05"]["receipts"][-1]["parts"][16][1] = '"other"'
    c["M06"]["logs"][17]["requestParameters"]["partNumber"] = "16"
    c["M07"]["receipts"][17]["retries"] = 1
    c["M08"]["logs"][17]["userIdentity"] = {"type": "AWSService", "invokedBy": "example"}
    del c["M08"]["logs"][17]["tlsDetails"]
    c["M09"]["scope"]["separate_custody"] = False
    c["M10"]["logs"].pop()
    # M11: part 17 was also sent once over a classical connection.
    earlier = deepcopy(c["M11"]["logs"][17])
    earlier.update(eventID="earlier-event", requestID="earlier-request", tlsDetails=OLD.copy())
    c["M11"]["logs"].append(earlier)
    c["M12"] = build(parts=(1, 5, 14))
    # M13: a second request uploads part 16 again. Nothing in the evidence uploads part 17.
    c["M13"] = build(parts=range(1, 33))
    c["M13"]["receipts"][17].update(part=16, etag='"example-16"')
    c["M13"]["logs"][17]["requestParameters"]["partNumber"] = "16"
    # M14: receipts and log are identical to M01 and agree with each other. S3 reports 33 parts.
    c["M14"] = build(parts=range(1, 33))
    c["M14"]["objects"][0]["parts"] = 33
    # M15: the object was written again after the scheduled window closed.
    c["M15"] = build(parts=range(1, 33))
    c["M15"]["objects"][0]["modified"] = "2026-12-10T05:00:00Z"
    # M16: the upload is clean. A later download of the same object used a classical connection.
    c["M16"] = build(parts=range(1, 33))
    c["M16"]["logs"].append(read_event(c["M16"], OLD))
    for bundle in c.values():
        bundle["synthetic"] = True
    return c
