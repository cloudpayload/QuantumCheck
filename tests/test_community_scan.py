"""Offline integration checks for Community. No real accounts or API calls."""
from copy import deepcopy
from datetime import datetime, timezone
import gzip
from importlib.util import find_spec
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from quantumcheck.aws_common import PageError, READS, request
from quantumcheck.aws_demo import ACCOUNT, DemoSession, REGION
from quantumcheck.aws_session import LiveSession, InactiveLogin, signed_in
from quantumcheck.community_scan import assess, SetupError


NOW = datetime(2026, 4, 1, 15, 30, tzinfo=timezone.utc)


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.client = DemoSession(NOW)
        self.events = json.loads(gzip.decompress(self.client.body))["Records"]

    def scan(self, *events, **kwargs):
        if events:
            self.client.body = gzip.compress(json.dumps({"Records": events}).encode())
        return assess(session=self.client, now=NOW, **kwargs)

    def test_fictional_check_uses_real_pipeline(self):
        with patch("quantumcheck.community_scan.signed_in", side_effect=AssertionError):
            demo = assess(demo=True, now=NOW)
        self.assertEqual(demo["account"], "Fictional")
        self.assertTrue(demo["demo"])
        self.assertEqual(demo["counts"], dict(hybrid=2, classical=1, unknown=0))
        self.assertEqual(demo["log_sample"]["files"], 1)
        self.assertEqual(demo["log_sample"]["requests"], 3)
        self.assertEqual(demo["counts"], demo["upload_counts"])
        self.assertEqual(self.scan(), dict(demo, demo=False, account="Ending in 0000"))
        apps = {row["name"]: row for row in demo["applications"]}
        self.assertEqual(apps["payroll-backup"]["counts"], dict(hybrid=1, classical=1, unknown=0))
        self.assertEqual(apps["Photo archive"]["confidence"], "high")
        self.assertEqual(apps["invoice-export"]["routes"], [])
        self.assertEqual([row["logging"]["state"] for row in demo["buckets"]],
                         ["disabled", "enabled", "enabled"])
        for secret in (ACCOUNT, "Role", "arn:", "i-0123456789abcdef0", "aws-cli", self.client.key):
            self.assertNotIn(secret, json.dumps(demo))

    def test_login_only_and_expected_account(self):
        self.client.list_buckets = Mock(side_effect=AssertionError)
        self.client.describe_regions = Mock(side_effect=AssertionError)
        self.client.list_functions = Mock(side_effect=AssertionError)
        with self.assertRaisesRegex(SetupError, "differs"):
            self.scan(expected="111111111111")
        verified = self.scan(expected=ACCOUNT, login_only=True)
        self.assertNotIn("counts", verified)
        self.assertEqual(verified["regions"], [REGION])
        self.client.list_buckets.assert_not_called()
        self.client.describe_regions.assert_not_called()
        self.client.list_functions.assert_not_called()

    def test_invalid_values_fail_before_selection(self):
        with patch("quantumcheck.community_scan.signed_in") as verify:
            for options in (dict(days=0), dict(days=True), dict(max_files=121), dict(max_files=0),
                            dict(regions=["us-gov-west-1"]), dict(regions="us-east-1"),
                            dict(profile=" "), dict(expected=123), dict(expected="000"),
                            dict(demo=True, profile="work"), dict(demo=True, login_only=True),
                            dict(demo=True, app_map="work.csv"), dict(login_only=True, app_map="work.csv")):
                with self.subTest(options=options), self.assertRaises(SetupError):
                    assess(**options)
            verify.assert_not_called()

    def test_one_request_one_direction(self):
        put = self.events[0]
        get = dict(self.events[1], eventName="GetObject", readOnly=True)
        part = dict(self.events[2], eventName="UploadPart")
        result = self.scan(put, put, get, part,
                           dict(get, eventID="failed", errorCode="AccessDenied"),
                           dict(put, eventName="CompleteMultipartUpload", eventID="final"),
                           dict(put, eventName="CompleteMultipartUpload", eventID="retry", errorCode="Internal"),
                           dict(put, readOnly=True, eventID="wrong"),
                           dict(get, readOnly=False, eventID="wrong2"))
        self.assertEqual(result["log_sample"]["requests"], 3)
        self.assertEqual(result["download_counts"], dict(hybrid=1, classical=0, unknown=0))
        self.assertEqual(result["upload_counts"], dict(hybrid=1, classical=1, unknown=0))
        self.assertEqual(result["failed_completions"], 1)

    def test_conflicting_events_are_unknown(self):
        first, second, third = self.events
        duplicate = dict(first, tlsDetails=second["tlsDetails"])
        result = self.scan(first, duplicate, dict(second, tlsDetails={}), dict(third, eventID=""))
        self.assertEqual(result["counts"], dict(hybrid=0, classical=0, unknown=4))
        self.assertEqual(sum(r["requests"] for r in result["unmatched"]), 3)
        self.assertTrue(any("conflicting" in r["detail"] for r in result["issues"]))

    def test_service_calls_and_weak_host_hints_never_assigned(self):
        role, delegated, other = deepcopy(self.events)
        role["userIdentity"].pop("arn")
        delegated["userIdentity"]["onBehalfOf"] = {}
        other["userIdentity"] = {"type": "AWSService"}
        result = self.scan(role, delegated, other)
        self.assertEqual(result["counts"], dict(hybrid=0, classical=1, unknown=2))
        self.assertEqual(sum(r["requests"] for r in result["unmatched"]), 3)
        self.assertTrue(all(not row["routes"] for row in result["applications"]))
        payroll = next(row for row in result["applications"] if row["name"] == "payroll-backup")
        self.assertEqual(payroll["confidence"], "medium")

    def test_permissions_or_no_trails_are_distinct(self):
        self.client.describe_trails = Mock(return_value={"trailList": []})
        doc = self.scan()
        self.assertTrue(all(row["logging"]["state"] == "disabled" for row in doc["buckets"]))
        self.client.describe_trails.side_effect = PageError("access denied")
        doc = self.scan()
        self.assertTrue(all(row["logging"]["state"] == "unknown" for row in doc["buckets"]))
        self.assertEqual(doc["log_sample"]["files"], 0)
        self.assertEqual(doc["counts"], dict(hybrid=0, classical=0, unknown=0))
        self.assertTrue(all(not row["routes"] for row in doc["applications"]))

    def test_foreign_or_incomplete_inventory(self):
        self.client.describe_regions = Mock(side_effect=RuntimeError("sensitive AWS statement"))
        result = self.scan()
        self.assertEqual(result["region_scope"], "fallback")
        self.assertTrue(result["inventory_limited"])
        self.assertTrue(all(not row["routes"] for row in result["applications"]))
        self.assertNotIn("sensitive AWS statement", json.dumps(result))
        result = self.scan(regions=["us-east-2", "us-east-2"])
        self.assertEqual(result["region_scope"], "selected")
        self.assertEqual(result["regions"], ["us-east-2"])
        self.assertEqual(result["buckets"], [])
        self.assertEqual(result["log_sample"]["requests"], 0)

    def test_alias_replaces_corroborated_row_without_double_count(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "jobs.csv"
            csv = ("application,owner,priority,principal,bucket\n"
                   f"Payroll backup,IT,high,arn:aws:iam::{ACCOUNT}:role/PayrollRole,example-payroll\n")
            path.write_text(csv)
            doc = self.scan(app_map=path)
            self.assertEqual(len(doc["applications"]), 3)
            row = doc["applications"][0]
            self.assertEqual((row["name"], row["confidence"], row["priority"]),
                             ("Payroll backup", "mapped", "high"))
            self.assertEqual(row["counts"], dict(hybrid=1, classical=1, unknown=0))
            self.assertNotIn("PayrollRole", json.dumps(doc))
            path.write_text(csv.replace(ACCOUNT, "999999999999"))
            self.client.list_buckets = Mock()
            with self.assertRaisesRegex(SetupError, "verified account"):
                self.scan(app_map=path)
            self.client.list_buckets.assert_not_called()

    def test_reads_only(self):
        self.assertEqual(READS, {"list_functions", "describe_instances", "get_instance_profile",
                                 "get_caller_identity", "describe_regions", "list_buckets", "describe_trails",
                                 "list_objects_v2", "get_object", "get_event_selectors", "get_trail_status"})
        client = Mock()
        for operation in ("put_object", "delete_object", "update_trail", "create_bucket", "get_function"):
            with self.assertRaises(PageError):
                request(client, operation)
        self.assertEqual(client.mock_calls, [])


class SignInTests(unittest.TestCase):
    def test_ambiguous_signins_stop(self):
        one, two = DemoSession(NOW), DemoSession(NOW)
        one.describe_regions = Mock()
        two.describe_regions = Mock()
        with patch("quantumcheck.aws_session.profile_plan", return_value={"a": "sso", "b": "sso"}), \
                patch("quantumcheck.aws_session.LiveSession", side_effect=[one, two]), \
                patch("quantumcheck.aws_session.sys.stdin", io.StringIO("")), \
                self.assertRaisesRegex(SetupError, "--profile"):
            signed_in(None, None, None)
        one.describe_regions.assert_not_called()
        two.describe_regions.assert_not_called()

    def test_only_expired_credentials_can_be_safely_skipped(self):
        one = DemoSession(NOW)
        with patch("quantumcheck.aws_session.profile_plan", return_value={"a": "sso", "b": "browser"}), \
                patch("quantumcheck.aws_session.LiveSession", side_effect=[InactiveLogin("expired"), one]):
            self.assertIs(signed_in(None, None, None).session, one)
        with patch("quantumcheck.aws_session.profile_plan", return_value={"a": "sso", "b": "browser"}), \
                patch("quantumcheck.aws_session.LiveSession", side_effect=[one, SetupError("network issue")]), \
                self.assertRaisesRegex(SetupError, "safely choose"):
            signed_in(None, None, None)

    @unittest.skipUnless(find_spec("boto3"), "Optional AWS SDK")
    def test_untrusted_endpoint_ignored_and_no_ambient_profile_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config"
            config.write_text("[profile empty]\nregion = us-east-2\nendpoint_url = https://example.invalid\n")
            with patch.dict(os.environ, {"AWS_CONFIG_FILE": str(config),
                                         "AWS_SHARED_CREDENTIALS_FILE": folder + "/unused",
                                         "AWS_EC2_METADATA_DISABLED": "true",
                                         "AWS_ACCESS_KEY_ID": "example", "AWS_SECRET_ACCESS_KEY": "example",
                                         "AWS_ENDPOINT_URL": "https://example.invalid"}, clear=True), \
                    patch("botocore.httpsession.URLLib3Session.send", side_effect=AssertionError) as http:
                for profile in (None, "empty"):
                    session = LiveSession(profile)
                    self.assertNotIn("example.invalid", session.client("sts", region_name=REGION).meta.endpoint_url)
                    if profile:
                        self.assertIsNone(session._session.get_credentials())
                    else:
                        self.assertEqual(session._session.get_credentials().method, "env")
                http.assert_not_called()
