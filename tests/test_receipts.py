"""Offline checks with synthetic, low-level S3 requests and SDK responses."""

import unittest

from quantumcheck.receipts import from_response


class TestReceipts(unittest.TestCase):
    def setUp(self):
        self.params = {"Bucket": "example", "Key": "demo/object", "Body": object()}
        self.metadata = {
            "HTTPStatusCode": 200, "RequestId": "r1", "RetryAttempts": 0,
            "HTTPHeaders": {"x-amz-request-id": "r1", "x-amz-id-2": "extra"},
        }
        self.result = {"ResponseMetadata": self.metadata, "ETag": '"tag"'}

    def expected(self, operation, **fields):
        return dict(run="run1", op=operation, bucket="example", key="demo/object",
                    request="r1", retries=0, **fields)

    def test_put_projects_only_required_fields(self):
        result = from_response("run1", "PutObject", self.params, self.result)
        self.assertEqual(result, self.expected("PutObject"))

    def test_create_uses_response_upload_id(self):
        response = {"ResponseMetadata": self.metadata, "UploadId": "session"}
        result = from_response("run1", "CreateMultipartUpload", self.params, response)
        self.assertEqual(result, self.expected("CreateMultipartUpload", upload="session"))

    def test_part_uses_request_upload_id_and_response_etag(self):
        params = dict(self.params, UploadId="session", PartNumber=10000)
        result = from_response("run1", "UploadPart", params, self.result)
        self.assertEqual(result, self.expected("UploadPart", upload="session",
                                               part=10000, etag='"tag"'))

    def complete(self, parts):
        params = dict(self.params, UploadId="session", MultipartUpload={"Parts": parts})
        return from_response("run1", "CompleteMultipartUpload", params, self.result)

    def test_completion_preserves_exact_nonconsecutive_manifest(self):
        parts = [{"PartNumber": 1, "ETag": "a"}, {"PartNumber": 5, "ETag": "b"}]
        result = self.complete(parts)
        parts[0]["ETag"] = "changed"
        self.assertEqual(result, self.expected("CompleteMultipartUpload",
                                               upload="session", parts=[[1, "a"], [5, "b"]]))

    def test_rejects_incomplete_ambiguous_or_invalid_manifest(self):
        for numbers in ([], [1, 1], [2, 1], [0], [10001], [True], ["1"], [1.0]):
            with self.subTest(numbers=numbers), self.assertRaises(ValueError):
                self.complete([{"PartNumber": n, "ETag": "a"} for n in numbers])
        for parts in (None, {}, [None], [{"PartNumber": 1}], [{"ETag": "a"}]):
            with self.subTest(parts=parts), self.assertRaises(ValueError):
                self.complete(parts)

    def test_rejects_embedded_error_even_after_200(self):
        self.result["Error"] = {"Code": "InvalidPart"}
        with self.assertRaises(ValueError):
            self.complete([{"PartNumber": 1, "ETag": "a"}])

    def test_preserves_retry_count_without_headers(self):
        self.metadata.pop("HTTPHeaders")
        self.metadata["RetryAttempts"] = 2
        receipt = from_response("run1", "PutObject", self.params, self.result)
        self.assertEqual(receipt["retries"], 2)

    def test_rejects_invalid_metadata_and_conflicting_request_ids(self):
        for override in (
            {"RequestId": ""}, {"RequestId": None}, {"HTTPStatusCode": 403},
            {"HTTPHeaders": {"X-Amz-Request-Id": "other"}}, {"HTTPHeaders": []},
            {"RetryAttempts": -1}, {"RetryAttempts": True}, {"RetryAttempts": None},
        ):
            response = dict(self.result, ResponseMetadata=dict(self.metadata, **override))
            with self.subTest(override=override), self.assertRaises(ValueError):
                from_response("run1", "PutObject", self.params, response)

    def test_missing_fields_and_unrecognized_operations(self):
        for op, params, result in (
            ("PutObject", self.params, None),
            ("PutObject", None, self.result),
            ("PutObject", self.params, {"ResponseMetadata": self.metadata}),
            ("PutObject", self.params, {"ETag": "tag"}),
            ("PutObject", dict(self.params, Key=" "), self.result),
            ("UploadPartCopy", self.params, self.result),
            ("UploadPart", dict(self.params, PartNumber=1), self.result),
            ("UploadPart", dict(self.params, UploadId="session"), self.result),
            ("CreateMultipartUpload", self.params, self.result),
            ("CompleteMultipartUpload", dict(self.params, UploadId="session"), self.result),
        ):
            with self.subTest(op=op), self.assertRaises(ValueError):
                from_response("run1", op, params, result)


if __name__ == "__main__":
    unittest.main()
