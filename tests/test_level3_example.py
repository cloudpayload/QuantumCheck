"""Offline check of the level 3 reference uploader. Skipped when boto3 is not installed.

The S3 client is stubbed. No request leaves this machine.
"""
import importlib.util
import tempfile
import unittest
from pathlib import Path

from quantumcheck.engine import review

try:
    import boto3
    from botocore.exceptions import ClientError
    from botocore.stub import Stubber
except ImportError:  # the package itself has no dependencies
    boto3 = None

ROOT = Path(__file__).resolve().parent.parent
USER = "arn:aws:iam::000000000000:user/example-uploader"
HYBRID = {"tlsVersion": "TLSv1.3", "keyExchange": "X25519MLKEM768"}


def meta(i):
    return {"HTTPStatusCode": 200, "RequestId": f"request-{i}", "RetryAttempts": 0,
            "HTTPHeaders": {"x-amz-request-id": f"request-{i}"}}


def events_for(receipts):
    """Build the CloudTrail-shaped events S3 would log for these receipts."""
    out = []
    for i, r in enumerate(receipts):
        params = dict(bucketName=r["bucket"], key=r["key"])
        if r["op"] in ("UploadPart", "CompleteMultipartUpload"):
            params["uploadId"] = r["upload"]
        if r["op"] == "UploadPart":
            params["partNumber"] = str(r["part"])
        out.append(dict(
            eventID=f"event-{i}", requestID=r["request"], eventSource="s3.amazonaws.com",
            eventCategory="Data", eventType="AwsApiCall", eventName=r["op"], readOnly=False,
            userIdentity=dict(type="IAMUser", arn=USER), eventTime="2026-12-21T02:10:00Z",
            recipientAccountId="000000000000", awsRegion="us-east-1", requestParameters=params,
            tlsDetails=dict(HYBRID)))
    return out


@unittest.skipIf(boto3 is None, "boto3 is not installed")
class ReferenceUploader(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "level3_upload", ROOT / "examples" / "level3_upload.py")
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "archive.bin"
        self.client = boto3.client("s3", region_name="us-east-1", aws_access_key_id="example",
                                   aws_secret_access_key="example")
        self.stub = Stubber(self.client)
        self.target = dict(Bucket="example-bucket", Key="archive/2026-12-21.bin")

    def tearDown(self):
        self.temp.cleanup()

    def bundle(self, receipts, parts):
        job = dict(run="run-1", bucket="example-bucket", key="archive/2026-12-21.bin",
                   account="000000000000", region="us-east-1", principal=USER,
                   start="2026-12-21T02:00:00Z", end="2026-12-21T03:00:00Z")
        scope = dict(direct=True, same_scope=True, separate_custody=True, settled=True,
                     export_reviewed=True)
        facts = [dict(run="run-1", parts=parts, modified="2026-12-21T02:10:00Z")]
        return review(3, scope, [job], facts, events_for(receipts), receipts)

    def test_multipart_upload_yields_one_receipt_per_request(self):
        self.path.write_bytes(b"x" * 20)
        self.stub.add_response("create_multipart_upload",
                               dict(self.target, UploadId="session-1", ResponseMetadata=meta(1)))
        for n in (1, 2, 3):
            self.stub.add_response("upload_part",
                                   {"ETag": f'"part-{n}"', "ResponseMetadata": meta(1 + n)})
        self.stub.add_response("complete_multipart_upload",
                               dict(self.target, ETag='"whole-3"', ResponseMetadata=meta(5)))
        with self.stub:
            receipts = self.module.upload(self.client, self.path, "example-bucket",
                                          "archive/2026-12-21.bin", "run-1", part_bytes=8)
        self.stub.assert_no_pending_responses()
        self.assertEqual([r["op"] for r in receipts],
                         ["CreateMultipartUpload", "UploadPart", "UploadPart", "UploadPart",
                          "CompleteMultipartUpload"])
        self.assertEqual(receipts[-1]["parts"],
                         [[1, '"part-1"'], [2, '"part-2"'], [3, '"part-3"']])
        self.assertEqual(len({r["request"] for r in receipts}), 5)
        result = self.bundle(receipts, 3)
        self.assertEqual((result["decision"], result["jobs"][0]["parts_matched"]), ("SUPPORTED", 3))
        # The same receipts against an object S3 reports with four parts must hold.
        self.assertEqual(self.bundle(receipts, 4)["decision"], "HOLD")

    def test_small_file_is_one_put_object(self):
        self.path.write_bytes(b"x" * 5)
        self.stub.add_response("put_object", {"ETag": '"single"', "ResponseMetadata": meta(1)})
        with self.stub:
            receipts = self.module.upload(self.client, self.path, "example-bucket",
                                          "archive/2026-12-21.bin", "run-1", part_bytes=8)
        self.assertEqual([r["op"] for r in receipts], ["PutObject"])
        self.assertEqual(self.bundle(receipts, 0)["decision"], "SUPPORTED")

    def test_a_failed_call_keeps_the_receipts_gathered_so_far(self):
        self.path.write_bytes(b"x" * 20)
        self.stub.add_response("create_multipart_upload",
                               dict(self.target, UploadId="session-1", ResponseMetadata=meta(1)))
        self.stub.add_response("upload_part", {"ETag": '"part-1"', "ResponseMetadata": meta(2)})
        self.stub.add_client_error("upload_part", "SlowDown")
        receipts = []
        with self.stub, self.assertRaises(ClientError):
            self.module.upload(self.client, self.path, "example-bucket", "archive/2026-12-21.bin",
                               "run-1", part_bytes=8, receipts=receipts)
        self.assertEqual([r["op"] for r in receipts], ["CreateMultipartUpload", "UploadPart"])
        self.assertEqual(self.bundle(receipts, 3)["decision"], "HOLD")


if __name__ == "__main__":
    unittest.main()
