"""Check attribution of failed upload completions without contacting AWS."""
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quantumcheck.aws_demo import ACCOUNT, DemoSession, REGION
from quantumcheck.aws_s3 import transfers
from quantumcheck.community_scan import assess


NOW = datetime(2026, 4, 1, 15, 30, tzinfo=timezone.utc)


class DeliveryMappingTests(unittest.TestCase):
    def setUp(self):
        self.session = DemoSession(NOW)
        self.payroll, _, self.photo = json.loads(gzip.decompress(self.session.body))["Records"]
        self.failed = dict(self.photo, eventID="failure", eventName="CompleteMultipartUpload",
                           errorCode="InvalidPart", errorMessage="private error text")
        self.failed["requestParameters"] = dict(self.photo["requestParameters"],
                                                key="private-object", uploadId="private-id")

    def review(self, *events, **options):
        self.session.body = gzip.compress(json.dumps({"Records": events}).encode())
        result = assess(session=self.session, now=NOW, **options)
        apps = {a["name"]: a for a in result["applications"]}
        self.assertEqual(result["failed_completions"], result["unmatched_failures"] +
                         sum(a["failed_completions"] for a in result["applications"]))
        for secret in (ACCOUNT, "PhotoRole", "arn:", "private error text", "private-object", "private-id"):
            self.assertNotIn(secret, json.dumps(result))
        return result, apps

    def test_attempts_belong_to_the_sender_even_when_another_app_is_first(self):
        failures = [dict(self.failed, eventID=f"failure-{i}") for i in range(3)]
        result, apps = self.review(self.payroll, self.photo, *failures, failures[0])
        self.assertEqual(result["counts"], dict(classical=1, hybrid=1, unknown=0))
        self.assertEqual(result["log_sample"]["requests"], 2)
        self.assertEqual(result["failed_completions"], 3)
        self.assertEqual(apps["payroll-backup"]["failed_completions"], 0)
        self.assertEqual(apps["Photo archive"]["failed_completions"], 3)
        self.assertEqual(apps["Photo archive"]["routes"][0]["requests"], 1)

    def test_unverified_senders_do_not_inherit_the_bucket_owner(self):
        identity = self.photo["userIdentity"]
        weak = deepcopy(identity)
        del weak["arn"]
        candidates = [weak, None, dict(identity, invokedByDelegate="unknown"),
                      dict(identity, onBehalfOf={}), dict(identity, accountId="999999999999")]
        failures = [dict(self.failed, eventID=f"failure-{i}", userIdentity=identity)
                    for i, identity in enumerate(candidates)]
        result, apps = self.review(self.photo, *failures, dict(self.failed, eventID=""))
        self.assertEqual(result["unmatched_failures"], len(failures) + 1)
        self.assertEqual(apps["Photo archive"]["failed_completions"], 0)
        self.assertEqual(result["unmatched"], [])

    def test_owner_map_preserves_a_separate_failure_only_row(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "map.csv"
            path.write_text("application,owner,priority,principal,bucket\n"
                            f"Photo backup,IT,normal,arn:aws:iam::{ACCOUNT}:role/PhotoRole,example-photos\n")
            other_bucket = dict(self.failed, requestParameters={"bucketName": "example-invoices"})
            result, apps = self.review(self.photo, other_bucket, app_map=path)
            self.assertEqual(apps["Photo backup"]["failed_completions"], 0)
            self.assertEqual(apps["Photo archive"]["failed_completions"], 1)
            self.assertEqual(apps["Photo archive"]["routes"], [])
            self.assertEqual(result["log_sample"]["requests"], 1)
            conflict = dict(self.failed["userIdentity"], principalId="wrong:session")
            result, apps = self.review(self.failed, dict(self.failed, eventID="other", userIdentity=conflict),
                                       dict(self.failed, eventID="collision"),
                                       dict(self.failed, eventID="collision", errorCode="Other"), app_map=path)
            self.assertEqual(apps["Photo backup"]["failed_completions"], 1)
            self.assertEqual(result["unmatched_failures"], 3)
            self.assertEqual(result["log_sample"]["requests"], 0)
            self.assertEqual(sum(result["counts"].values()), 0)

    def test_only_in_scope_failed_completion_records_are_counted(self):
        result, apps = self.review(self.failed, dict(self.failed, eventID="foreign", awsRegion="eu-west-1"),
                                   dict(self.failed, eventID="wrong", readOnly=True),
                                   dict(self.failed, eventID="part", eventName="UploadPart"),
                                   dict(self.photo, eventID="other", eventName="CompleteMultipartUpload"))
        self.assertEqual(result["failed_completions"], 1)
        self.assertEqual(apps["Photo archive"]["failed_completions"], 1)
        self.assertEqual(result["log_sample"]["requests"], 0)
        self.assertEqual(transfers([self.failed], {"example-photos": REGION}, ACCOUNT, []), ([], 1))
