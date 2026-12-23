"""Synthetic AWS inventory and attribution checks. Never send a network request."""
from datetime import datetime, timezone
from importlib.util import find_spec
import unittest
from unittest.mock import Mock, call, patch

from quantumcheck import aws_workloads as workloads
from quantumcheck.aws_common import Issue, PageError
from quantumcheck.aws_workloads import discover_workloads, resolve_workload

ACCOUNT, OTHER, REGION = "123456789012", "000000000000", "us-east-2"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/service-role/BackupRole"
SERVER_ROLE = f"arn:aws:iam::{ACCOUNT}:role/ServerRole"
PROFILE = f"arn:aws:iam::{ACCOUNT}:instance-profile/managed/ServerProfile"
INSTANCE = "i-0123456789abcdef0"
FUNCTION = "Nightly-Backup"
FUNCTION_ARN = f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{FUNCTION}"
LAMBDA = dict(FunctionName=FUNCTION, FunctionArn=FUNCTION_ARN, Role=ROLE)
EC2 = dict(InstanceId=INSTANCE, State={"Name": "running"}, IamInstanceProfile={"Arn": PROFILE},
           Tags=[{"Key": "Name", "Value": "Accounts server"}])
IAM = dict(Arn=PROFILE, InstanceProfileName="ServerProfile", Roles=[{"Arn": SERVER_ROLE}])


def caller(role=ROLE, session=FUNCTION):
    name = role.split("/")[-1]
    return dict(type="AssumedRole", arn=f"arn:aws:sts::{ACCOUNT}:assumed-role/{name}/{session}",
                accountId=ACCOUNT, principalId=f"AROAEXAMPLE:{session}",
                sessionContext=dict(sessionIssuer=dict(arn=role, accountId=ACCOUNT, type="Role",
                                                       userName=name, principalId="AROAEXAMPLE")))


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        self.aws = self.session.client.return_value
        self.aws.list_functions.return_value = {"Functions": [dict(LAMBDA, Environment={"Variables": {"TEST": "private"}})]}
        self.aws.describe_instances.return_value = {"Reservations": [{"OwnerId": ACCOUNT, "Instances": [
            dict(EC2, PrivateIpAddress="10.0.0.1", PublicDnsName="private")]}]}
        self.aws.get_instance_profile.return_value = {"InstanceProfile": IAM}

    def scan(self):
        inventory, issues = discover_workloads(self.session, ACCOUNT, [REGION, REGION])
        for row in inventory:
            self.assertEqual(set(row), {"type", "name", "region", "instance", "role"})
        self.assertNotIn("private", repr((inventory, issues)))
        for issue in issues:
            self.assertIsInstance(issue, Issue)
            self.assertNotIn(ACCOUNT, repr(issue))
            self.assertNotIn(INSTANCE, repr(issue))
        return inventory, issues

    def test_minimized_inventory_and_scoped_iam_lookup(self):
        rows, issues = self.scan()
        self.assertEqual(issues, [])
        self.assertEqual(rows, [dict(type="Lambda", name=FUNCTION, region=REGION, instance="", role=ROLE),
                                dict(type="EC2", name="Accounts server", region=REGION,
                                     instance=INSTANCE, role=SERVER_ROLE)])
        self.session.client.assert_has_calls([call("lambda", region_name=REGION),
                                              call("ec2", region_name=REGION),
                                              call("iam", region_name="us-east-1")], any_order=True)
        self.aws.list_functions.assert_called_once_with(MaxItems=50)
        self.aws.describe_instances.assert_called_once()
        self.aws.get_instance_profile.assert_called_once_with(InstanceProfileName="ServerProfile")

    def test_safe_scope(self):
        for account, regions in [(None, [REGION]), (ACCOUNT, ["us-gov-east-1"]), (ACCOUNT, ["cn-north-1"]),
                                 (ACCOUNT, ["us-east-1/invalid"]), (ACCOUNT, REGION)]:
            with self.assertRaises(ValueError):
                discover_workloads(self.session, account, regions)
        self.assertEqual(discover_workloads(self.session, ACCOUNT, []), ([], []))
        self.session.client.assert_not_called()

    def test_dedup_pages_and_shared_profile(self):
        self.aws.list_functions.side_effect = [{"Functions": [LAMBDA], "NextMarker": "a"}, {"Functions": [LAMBDA]}]
        self.aws.describe_instances.side_effect = [
            {"Reservations": [{"Instances": [EC2]}], "NextToken": "b"},
            {"Reservations": [{"Instances": [dict(EC2, InstanceId="i-11223344")]}]}]
        rows, issues = self.scan()
        self.assertEqual((len(rows), issues), (3, []))
        self.aws.list_functions.assert_called_with(MaxItems=50, Marker="a")
        self.assertEqual(self.aws.describe_instances.call_args.kwargs["NextToken"], "b")
        self.aws.get_instance_profile.assert_called_once()
        self.assertEqual(resolve_workload(caller(SERVER_ROLE, INSTANCE), rows, ACCOUNT)[:2], (None, "unknown"))

    def test_no_profiles_no_iam_client_and_no_unsafe_labels(self):
        tags = ["<script>", "10.20.30.40", INSTANCE, ACCOUNT, "name\nprivate", "name@private.tld",
                "AKIA" + "X" * 16, "number 1234-5678-9012"]
        self.aws.describe_instances.return_value = {"Reservations": [{"Instances": [
            dict(InstanceId=f"i-{i:08x}", Tags=[dict(Key="Name", Value=value)]) for i, value in enumerate(tags)]}]}
        rows, issues = self.scan()
        self.assertEqual(issues, [])
        self.assertEqual(len({r["name"] for r in rows}), len(tags) + 1)
        for row in rows[1:]:
            self.assertTrue(row["name"].startswith("Unnamed EC2 server "))
            self.assertEqual(row["role"], "")
        self.assertNotIn(call("iam", region_name="us-east-1"), self.session.client.call_args_list)
        self.aws.get_instance_profile.assert_not_called()

    def test_denied_partial_does_not_create_spurious_unique_role(self):
        self.aws.describe_instances.side_effect = RuntimeError("private " + ACCOUNT)
        rows, issues = self.scan()
        self.assertEqual((len(rows), len(issues)), (1, 1))
        self.assertEqual(resolve_workload(caller(), rows, ACCOUNT)[:2], (None, "unknown"))
        scope = dict(credentialsIssuedTo=FUNCTION_ARN, issuerType="AWS::Lambda::Function")
        self.assertEqual(resolve_workload(dict(caller(), inScopeOf=scope), rows, ACCOUNT)[:2], (0, "high"))

    def test_malformed_and_foreign_data_do_not_trigger_iam(self):
        self.aws.list_functions.return_value = {"Functions": [dict(LAMBDA, Role=ROLE.replace(ACCOUNT, OTHER)),
                                                             dict(LAMBDA, FunctionArn="bad"), None]}
        self.aws.describe_instances.return_value = {"Reservations": [{"Instances": [
            dict(EC2, IamInstanceProfile={"Arn": PROFILE.replace(ACCOUNT, OTHER)}), dict(EC2, InstanceId="bad")]}]}
        rows, issues = self.scan()
        self.assertEqual((rows, len(issues)), ([], 2))
        self.aws.get_instance_profile.assert_not_called()

    def test_profile_failures_are_not_guessed_from_server_name(self):
        for response in [PageError("private " + ACCOUNT), {"InstanceProfile": dict(IAM, Arn="different")},
                         {"InstanceProfile": dict(IAM, Roles=[])},
                         {"InstanceProfile": dict(IAM, Roles=[{"Arn": ROLE.replace(ACCOUNT, OTHER)}])}]:
            self.aws.get_instance_profile.side_effect = [response]
            rows, issues = self.scan()
            self.assertEqual((rows[1]["role"], len(issues)), ("", 1))

    def test_caps_and_repeated_tokens(self):
        self.aws.list_functions.return_value = {"Functions": [LAMBDA], "NextMarker": "same"}
        self.aws.describe_instances.return_value = {"Reservations": [{"Instances": [EC2]}], "NextToken": "same"}
        with patch.object(workloads, "MAX_PROFILES", 0):
            rows, issues = self.scan()
        self.assertEqual((len(rows), len(issues)), (2, 3))
        self.assertEqual(self.aws.list_functions.call_count, 2)
        self.assertEqual(self.aws.describe_instances.call_count, 2)
        self.aws.get_instance_profile.assert_not_called()
        with patch.object(workloads, "MAX_PAGES", 1), patch.object(workloads, "MAX_REGIONS", 1):
            rows, issues = discover_workloads(self.session, ACCOUNT, [REGION, "us-west-1"])
        self.assertEqual((len(rows), len(issues)), (2, 3))
        self.assertEqual(self.aws.list_functions.call_count, 3)
        self.assertEqual(self.aws.describe_instances.call_count, 3)

    def test_conflicting_duplicate_prevents_attribution(self):
        self.aws.list_functions.return_value = {"Functions": [LAMBDA, dict(LAMBDA, Role=SERVER_ROLE), LAMBDA]}
        rows, issues = self.scan()
        self.assertEqual(([r["type"] for r in rows], len(issues)), (["EC2"], 1))

    def test_unexpected_response_size_is_rejected(self):
        self.aws.describe_instances.return_value = {"Reservations": [{"Instances": [EC2] * 101}]}
        self.aws.list_functions.return_value = {"Functions": [LAMBDA] * 51}
        rows, issues = self.scan()
        self.assertEqual((rows, len(issues)), ([], 2))
        self.aws.get_instance_profile.assert_not_called()


class AttributionTests(unittest.TestCase):
    def setUp(self):
        self.inventory = [dict(type="Lambda", name=FUNCTION, region=REGION, instance="", role=ROLE),
                          dict(type="EC2", name="Accounts server", region=REGION, instance=INSTANCE, role=SERVER_ROLE)]

    def check(self, identity, expected=(None, "unknown")):
        index, confidence, explanation = resolve_workload(identity, self.inventory, ACCOUNT)
        self.assertEqual((index, confidence), expected)
        for value in [ACCOUNT, ROLE, INSTANCE, FUNCTION, "AROAEXAMPLE", "Accounts server"]:
            self.assertNotIn(value, explanation)

    def test_corroborated_and_role_only(self):
        self.check(caller(), (0, "high"))
        self.check(caller(SERVER_ROLE, INSTANCE), (1, "high"))
        self.check(caller(session="other"), (0, "medium"))
        self.check(caller(SERVER_ROLE, "other"), (1, "medium"))
        identity = caller()
        del identity["arn"], identity["principalId"]
        self.check(identity, (0, "medium"))

    def test_conflicts_and_ambiguous_callers(self):
        identity = caller()
        issuer = identity["sessionContext"]["sessionIssuer"]
        for bad in [None, {}, dict(identity, type="AWSService"), dict(identity, invokedBy="service"),
                    dict(identity, invokedByDelegate="service"), dict(identity, accountId=OTHER),
                    dict(identity, principalId="OTHER:" + FUNCTION), dict(identity, sessionContext=None),
                    dict(identity, arn=identity["arn"].replace(ACCOUNT, OTHER)),
                    dict(identity, arn=identity["arn"].replace("BackupRole", "other")),
                    dict(identity, sessionContext={"sessionIssuer": dict(issuer, accountId=OTHER)}),
                    dict(identity, sessionContext={"sessionIssuer": dict(issuer, userName="Other")}),
                    dict(identity, sessionContext={"sessionIssuer": dict(issuer, invokedBy="service")}),
                    dict(identity, principalId="AROAEXAMPLE:other:" + FUNCTION),
                    dict(identity, sessionContext={"sessionIssuer": issuer, "ec2RoleDelivery": "2.0"}),
                    caller(ROLE, INSTANCE), caller(SERVER_ROLE, FUNCTION), caller(SERVER_ROLE, "i-ffffffff")]:
            with self.subTest(identity=bad):
                self.check(bad)
        self.inventory.append(dict(self.inventory[0], region="us-west-2"))
        self.check(identity)
        self.check(caller(session="other"))

    def test_missing_or_invalid_inventory(self):
        for bad in [None, {}, [], [None], [dict(self.inventory[0], region=None)]]:
            self.assertEqual(resolve_workload(caller(), bad, ACCOUNT)[:2], (None, "unknown"))

    def test_credential_recipient_must_agree_with_issuer(self):
        scope = dict(credentialsIssuedTo=FUNCTION_ARN, sourceAccount=ACCOUNT, issuerType="AWS::Lambda::Function")
        self.inventory.append(dict(self.inventory[0], region="us-west-2"))
        self.check(dict(caller(), inScopeOf=scope), (0, "high"))
        for bad in [None, {"sourceArn": FUNCTION_ARN}, dict(scope, sourceAccount=OTHER),
                    dict(scope, issuerType="AWS::EC2::Instance"), dict(scope, credentialsIssuedTo=ROLE)]:
            self.check(dict(caller(), inScopeOf=bad))
        ec2_arn = f"arn:aws:ec2:{REGION}:{ACCOUNT}:instance/{INSTANCE}"
        self.check(dict(caller(SERVER_ROLE, INSTANCE), inScopeOf={"credentialsIssuedTo": ec2_arn}), (1, "high"))


@unittest.skipUnless(find_spec("boto3"), "optional AWS SDK")
class ModelTests(unittest.TestCase):
    @patch("botocore.httpsession.URLLib3Session.send", side_effect=AssertionError("offline tests only"))
    def test_read_shapes_with_stubber(self, send):
        import boto3
        from botocore.stub import Stubber
        sdk = boto3.Session(aws_access_key_id="example", aws_secret_access_key="example")
        clients = {k: sdk.client(k, region_name=REGION if k != "iam" else "us-east-1") for k in ("lambda", "ec2", "iam")}
        session = Mock()
        session.client.side_effect = lambda name, region_name: clients[name]
        stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
        role = dict(Path="/", RoleName="ServerRole", RoleId="A" * 21, Arn=SERVER_ROLE, CreateDate=stamp)
        profile = dict(IAM, Path="/managed/", InstanceProfileId="B" * 21, CreateDate=stamp, Roles=[role])
        with Stubber(clients["lambda"]) as functions, Stubber(clients["ec2"]) as servers, Stubber(clients["iam"]) as iam:
            functions.add_response("list_functions", {"Functions": [LAMBDA]})
            servers.add_response("describe_instances", {"Reservations": [{"Instances": [EC2]}]})
            iam.add_response("get_instance_profile", {"InstanceProfile": profile}, {"InstanceProfileName": "ServerProfile"})
            rows, issues = discover_workloads(session, ACCOUNT, [REGION])
            self.assertEqual(([r["role"] for r in rows], issues), ([ROLE, SERVER_ROLE], []))
            for stub in [functions, servers, iam]:
                stub.assert_no_pending_responses()
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
