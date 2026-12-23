"""Offline coverage checks for read-only CloudTrail configuration diagnosis."""
import unittest
from importlib.util import find_spec
from unittest.mock import Mock, patch

from quantumcheck import aws_logging
from quantumcheck.aws_common import PageError
from quantumcheck.aws_logging import audit_logging

ACCOUNT = "123456789012"
REGION = "us-east-2"
OTHER = "us-west-2"
ARN = f"arn:aws:cloudtrail:{REGION}:{ACCOUNT}:trail/example"
TRAIL = dict(TrailARN=ARN, HomeRegion=REGION, IsOrganizationTrail=False, IsMultiRegionTrail=True)
BUCKET = "fictional-records"
ROOT = f"arn:aws:s3:::{BUCKET}/"


def basic(*values, mode="All"):
    return dict(ReadWriteType=mode, DataResources=[dict(Type="AWS::S3::Object", Values=list(values))])


def advanced(*conditions):
    return dict(FieldSelectors=[
        dict(Field="eventCategory", Equals=["Data"]),
        dict(Field="resources.type", Equals=["AWS::S3::Object"]),
        *conditions])


class TrailAudit(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        self.cloud = self.session.client.return_value
        self.cloud.describe_trails.return_value = {"trailList": [dict(TRAIL)]}
        self.cloud.get_trail_status.return_value = {"IsLogging": True}
        self.cloud.get_event_selectors.return_value = {"EventSelectors": [basic("arn:aws:s3")]}

    def check(self, **rules):
        if rules:
            self.cloud.get_event_selectors.return_value = rules
        result, issues = audit_logging(self.session, ACCOUNT, {BUCKET: REGION})
        self.assertEqual(set(result[BUCKET]), {"state", "reason", "action"})
        self.assertNotIn(ACCOUNT, str(result[BUCKET]) + str(issues))
        self.assertNotIn(BUCKET, str(result[BUCKET]) + str(issues))
        return result[BUCKET], issues

    def test_no_buckets_no_requests(self):
        self.assertEqual(audit_logging(self.session, ACCOUNT, {}), ({}, []))
        self.session.client.assert_not_called()

    def test_malformed_scope_is_rejected_before_client_creation(self):
        for account, region in [("not-an-account", REGION), (ACCOUNT, "us-gov-west-1"),
                                (ACCOUNT, "cn-north-1"), (ACCOUNT, "us-east-1/here")]:
            with self.assertRaises(ValueError):
                audit_logging(self.session, account, {BUCKET: region})
        self.session.client.assert_not_called()

    def test_no_trail_or_paused_trail(self):
        self.cloud.describe_trails.return_value = {"trailList": []}
        result, issues = self.check()
        self.assertEqual((result["state"], issues), ("disabled", []))
        self.assertIn("No CloudTrail", result["reason"])
        self.cloud.describe_trails.return_value = {"trailList": [TRAIL]}
        self.cloud.get_trail_status.return_value = {"IsLogging": False}
        result, issues = self.check()
        self.assertEqual((result["state"], issues), ("disabled", []))
        self.assertIn("stopped", result["reason"])
        self.cloud.get_event_selectors.assert_not_called()

    def test_basic_rules_are_scoped_per_bucket(self):
        self.cloud.get_event_selectors.return_value = {"EventSelectors": [basic(ROOT, ROOT + "extra")]}
        result, issues = audit_logging(self.session, ACCOUNT, {BUCKET: REGION, BUCKET + "-2": REGION})
        self.assertEqual(result[BUCKET]["state"], "enabled")
        self.assertEqual(result[BUCKET + "-2"]["state"], "disabled")
        self.assertEqual(issues, [])
        self.cloud.describe_trails.assert_called_once_with(includeShadowTrails=True)
        self.cloud.get_trail_status.assert_called_once_with(Name=ARN)
        self.cloud.get_event_selectors.assert_called_once_with(TrailName=ARN)

    def test_basic_inclusions_exclusions_and_combined_rules(self):
        for rules, state in [
                ([basic("arn:aws:s3")], "enabled"),
                ([basic(ROOT + "payroll/")], "partial"),
                ([basic(ROOT, mode="ReadOnly")], "partial"),
                ([basic(ROOT, mode="WriteOnly")], "partial"),
                ([basic(ROOT, mode="ReadOnly"), basic(ROOT, mode="WriteOnly")], "enabled"),
                ([dict(IncludeManagementEvents=True)], "disabled"),
                ([dict(DataResources=[dict(Type="AWS::Lambda::Function")])], "disabled")]:
            with self.subTest(rules=rules):
                result, issues = self.check(EventSelectors=rules)
                self.assertEqual((result["state"], issues), (state, []))

    def test_basic_service_scope_requires_a_recognized_s3_prefix(self):
        for value in ("arn:aws:s3:::", "arn:aws:s3:::*", ROOT.rstrip("/"), "arn:aws-cn:s3"):
            with self.subTest(value=value):
                result, issues = self.check(EventSelectors=[basic(value)])
                self.assertEqual(result["state"], "unknown")
                self.assertTrue(issues)
        result, issues = self.check(EventSelectors=[basic(ROOT + "*")])
        self.assertEqual((result["state"], issues), ("partial", []))

    def test_advanced_differentiates_uploads_upload_parts_and_downloads(self):
        write = advanced(dict(Field="readOnly", Equals=["false"]))
        read = advanced(dict(Field="readOnly", Equals=["true"]))
        subset = advanced(dict(Field="eventName", Equals=["PutObject", "GetObject"]))
        result, issues = self.check(AdvancedEventSelectors=[subset])
        self.assertEqual((result["state"], issues), ("partial", []))
        self.assertIn("upload parts", result["reason"])
        for rules, state in [
                ([write, read], "enabled"), ([read], "partial"),
                ([advanced(dict(Field="eventName", NotStartsWith=["Get"]))], "partial"),
                ([advanced(dict(Field="eventName", Equals=["DeleteObject"]))], "disabled"),
                ([advanced(dict(Field="eventName", Equals=["PutObject"], EndsWith=["Part", "Object"]))], "enabled"),
                ([advanced(dict(Field="eventSource", NotEquals=["s3.amazonaws.com"]))], "disabled"),
                ([advanced(dict(Field="eventType", NotEquals=["AwsServiceEvent"]))], "enabled"),
                ([advanced(dict(Field="userIdentity.arn", Equals=["arn:aws:iam::example"]))], "partial"),
                ([advanced(dict(Field="sessionCredentialFromConsole", Equals=["true"]))], "partial"),
                ([dict(FieldSelectors=[dict(Field="eventCategory", Equals=["Management"])])], "disabled")]:
            with self.subTest(rules=rules):
                result, issues = self.check(AdvancedEventSelectors=rules)
                self.assertEqual((result["state"], issues), (state, []))

    def test_advanced_arn_inclusions_and_exclusions(self):
        for filters, state in [
                (dict(StartsWith=[ROOT]), "enabled"),
                (dict(StartsWith=["arn:aws:s3:::other/"]), "disabled"),
                (dict(StartsWith=[ROOT + "prefix"]), "partial"),
                (dict(StartsWith=[ROOT], NotStartsWith=[ROOT + "secret/"]), "partial"),
                (dict(StartsWith=[ROOT], NotStartsWith=[ROOT]), "disabled"),
                (dict(Equals=[ROOT + "file"]), "partial"),
                (dict(NotEquals=[ROOT + "file"]), "partial"),
                (dict(NotStartsWith=["arn:aws:s3:::other/"]), "enabled"),
                (dict(NotStartsWith=[ROOT]), "disabled"),
                (dict(NotEndsWith=[".tar"]), "partial"),
                (dict(EndsWith=[".png"]), "partial")]:
            with self.subTest(filters=filters):
                result, issues = self.check(AdvancedEventSelectors=[
                    advanced(dict(Field="resources.ARN", **filters))])
                self.assertEqual((result["state"], issues), (state, []))

    def test_malformed_rules_never_claim_coverage_or_disabled(self):
        for rules in [
                dict(EventSelectors=[]), dict(EventSelectors=[{}]),
                dict(EventSelectors=[basic(ROOT, mode="unexpected")]),
                dict(EventSelectors=[basic("")]), dict(EventSelectors=[basic([])]),
                dict(EventSelectors=[basic(ROOT)], TrailARN=ARN + "-different"),
                dict(EventSelectors=[basic(ROOT)], AdvancedEventSelectors=[advanced()]),
                dict(AdvancedEventSelectors=[dict(FieldSelectors=[])]),
                dict(AdvancedEventSelectors=[advanced(dict(Field="resources.ARN", Unknown=["foo"]))]),
                dict(AdvancedEventSelectors=[advanced(dict(Field="unknown", Equals=["foo"]))]),
                dict(AdvancedEventSelectors=[advanced(dict(Field="resources.type", Equals=["other"]))])]:
            with self.subTest(rules=rules):
                result, issues = self.check(**rules)
                self.assertEqual(result["state"], "unknown")
                self.assertTrue(issues)

    def test_delivery_error_is_not_echoed(self):
        self.cloud.get_trail_status.return_value = {"IsLogging": True, "LatestDeliveryError": "private text"}
        result, issues = self.check()
        self.assertEqual(result["state"], "unknown")
        self.assertIn("storage", result["reason"])
        self.assertNotIn("private text", str((result, issues)))

    def test_permissions_unavailable_do_not_mean_disabled(self):
        for operation in ("describe_trails", "get_trail_status", "get_event_selectors"):
            with self.subTest(operation=operation):
                method = getattr(self.cloud, operation)
                method.side_effect = PageError("access denied")
                result, issues = self.check()
                self.assertEqual(result["state"], "unknown")
                self.assertIn("access denied", result["reason"])
                self.assertEqual(len(issues), 1)
                method.side_effect = None

    def test_no_foreign_or_organization_trail_access(self):
        for trail in [dict(TRAIL, IsOrganizationTrail=True), dict(TRAIL, HomeRegion=OTHER),
                      dict(TRAIL, HomeRegion="cn-north-1", TrailARN=ARN.replace(REGION, "cn-north-1")),
                      dict(TRAIL, TrailARN=ARN.replace(ACCOUNT, "999999999999")), {}]:
            with self.subTest(trail=trail):
                self.cloud.describe_trails.return_value = {"trailList": [trail]}
                result, issues = self.check()
                self.assertEqual(result["state"], "unknown")
                self.assertTrue(issues)
                self.cloud.get_trail_status.assert_not_called()

    def test_direct_logging_and_independent_unresolved_org_trail(self):
        self.cloud.describe_trails.return_value = {"trailList": [
            TRAIL, dict(TRAIL, TrailARN=ARN + "-organization", IsOrganizationTrail=True)]}
        result, issues = self.check()
        self.assertEqual(result["state"], "enabled")
        self.assertIn("organization", issues[0].detail)
        self.cloud.get_trail_status.assert_called_once_with(Name=ARN)
        result, issues = self.check(EventSelectors=[basic(ROOT, mode="WriteOnly")])
        self.assertEqual(result["state"], "unknown")
        self.assertTrue(issues)

    def test_other_region_needs_explicit_multi_region_flag_and_visibility(self):
        self.cloud.describe_trails.side_effect = [
            {"trailList": [TRAIL]}, {"trailList": []}]
        result, issues = audit_logging(self.session, ACCOUNT, {BUCKET: REGION, "another": OTHER})
        self.assertEqual(result["another"]["state"], "unknown")
        self.assertEqual(issues[0].region, OTHER)
        self.assertIn("multi-region", issues[0].detail)
        self.assertEqual(result[BUCKET]["state"], "enabled")
        self.cloud.describe_trails.side_effect = None
        self.cloud.get_trail_status.reset_mock()
        missing_flag = dict(TRAIL)
        del missing_flag["IsMultiRegionTrail"]
        self.cloud.describe_trails.return_value = {"trailList": [missing_flag]}
        result, issues = audit_logging(self.session, ACCOUNT, {"another": OTHER})
        self.assertEqual(result["another"]["state"], "unknown")
        self.assertTrue(issues)
        self.cloud.get_trail_status.assert_not_called()

    def test_home_region_lookups_are_cached(self):
        buckets = {BUCKET: REGION, "another": OTHER}
        self.cloud.describe_trails.return_value = {"trailList": [TRAIL, TRAIL]}
        result, issues = audit_logging(self.session, ACCOUNT, buckets)
        self.assertEqual({r["state"] for r in result.values()}, {"enabled"})
        self.assertFalse(issues)
        self.cloud.get_trail_status.assert_called_once_with(Name=ARN)
        self.cloud.get_event_selectors.assert_called_once_with(TrailName=ARN)
        self.assertEqual(self.cloud.describe_trails.call_count, 2)
        self.cloud.describe_trails.return_value = {"trailList": [dict(TRAIL, IsMultiRegionTrail=False)]}
        result, issues = audit_logging(self.session, ACCOUNT, buckets)
        self.assertEqual(result["another"]["state"], "disabled")
        self.assertEqual(result[BUCKET]["state"], "enabled")

    def test_multi_region_shadow_uses_trail_home(self):
        result, issues = audit_logging(self.session, ACCOUNT, {BUCKET: OTHER})
        self.assertEqual(result[BUCKET]["state"], "enabled")
        self.assertEqual([c.kwargs["region_name"] for c in self.session.client.call_args_list], [OTHER, REGION])

    def test_request_limits_and_incomplete_trail_set(self):
        self.cloud.describe_trails.return_value = {"trailList": [TRAIL, dict(TRAIL, TrailARN=ARN + "-extra")]}
        self.cloud.get_event_selectors.return_value = {"EventSelectors": [basic(ROOT + "subfolder/")]}
        with patch.object(aws_logging, "MAX_REGIONS", 1), patch.object(aws_logging, "MAX_TRAILS", 1):
            results, issues = audit_logging(self.session, ACCOUNT, {BUCKET: REGION, "another": OTHER})
        self.assertEqual({r["state"] for r in results.values()}, {"unknown"})
        self.assertEqual(len(issues), 2)
        self.cloud.get_trail_status.assert_called_once_with(Name=ARN)
        self.cloud.describe_trails.assert_called_once()

    @unittest.skipUnless(find_spec("boto3"), "optional SDK")
    def test_cloudtrail_api_shapes_without_network(self):
        import boto3
        from botocore.stub import Stubber
        with patch("botocore.httpsession.URLLib3Session.send", side_effect=AssertionError("No HTTP")) as http:
            session = boto3.Session(aws_access_key_id="fake", aws_secret_access_key="fake", region_name=REGION)
            client = session.client("cloudtrail")
            with Stubber(client) as stub:
                stub.add_response("describe_trails", {"trailList": [TRAIL]}, {"includeShadowTrails": True})
                stub.add_response("get_trail_status", {"IsLogging": True}, {"Name": ARN})
                stub.add_response("get_event_selectors", {"TrailARN": ARN, "EventSelectors": [basic(ROOT)]},
                                  {"TrailName": ARN})
                results, issues = audit_logging(Mock(client=Mock(return_value=client)), ACCOUNT, {BUCKET: REGION})
                self.assertEqual((results[BUCKET]["state"], issues), ("enabled", []))
                stub.assert_no_pending_responses()
            http.assert_not_called()
