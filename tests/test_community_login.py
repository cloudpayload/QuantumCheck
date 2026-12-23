"""Exercise profile selection, CLI sign-in region and the SDK with all network calls blocked."""
from importlib.util import find_spec
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from quantumcheck.aws_session import LiveSession
from quantumcheck.aws_login import profile_plan, _noninteractive_cli
from tests.test_cli import call


@unittest.skipUnless(find_spec("boto3"), "AWS libraries are optional")
class LoginRegression(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.config = Path(home.name) / "config"
        self.config.write_text("[profile quantumcheck-console]\n"
                               "login_session = arn:aws:iam::000000000000:user/Example\n"
                               "[profile other]\nregion = us-east-2\n")
        self.original = self.config.read_bytes()
        env = patch.dict(os.environ, {"HOME": home.name, "AWS_CONFIG_FILE": str(self.config),
                         "AWS_SHARED_CREDENTIALS_FILE": str(self.config.parent / "missing"),
                         "AWS_EC2_METADATA_DISABLED": "true"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        http = patch("botocore.httpsession.URLLib3Session.send", side_effect=AssertionError("No network"))
        self.blocked = http.start()
        self.addCleanup(http.stop)

    def tearDown(self):
        self.blocked.assert_not_called()
        self.assertEqual(self.original, self.config.read_bytes())

    def test_browser_profile_selection_and_missing_region_fallback(self):
        self.assertEqual(profile_plan(None), {"quantumcheck-console": "browser"})
        with patch("quantumcheck.aws_login.shutil.which", return_value=str(self.config.parent / "aws")), \
                patch("quantumcheck.aws_login._noninteractive_cli") as login:
            login.return_value.communicate.return_value = (b'{"Version":1,"AccessKeyId":"example",'
                b'"SecretAccessKey":"synthetic","SessionToken":"fixture"}', b"")
            login.return_value.returncode = 0
            for region in (None, "us-east-2"):
                session = LiveSession("quantumcheck-console", automatic="browser", region=region)
                self.assertEqual(session.region_name, region or "us-east-1")
                self.assertEqual(session._session.get_credentials().method, "custom-process")
                self.assertEqual(login.call_args.kwargs["region"], region or "us-east-1")
                self.assertIn("--no-cli-auto-prompt", login.call_args.args[0])
        with patch("quantumcheck.aws_login._LoginCommand") as command:
            _noninteractive_cli(["aws"], region="us-east-2")
            env = command.call_args.kwargs["env"]
            self.assertEqual((env["AWS_REGION"], env["AWS_DEFAULT_REGION"]), ("us-east-2", "us-east-2"))
        self.assertNotIn("AWS_DEFAULT_REGION", os.environ)
        self.assertNotIn("AWS_REGION", os.environ)

    def test_missing_region_error_not_mislabeled_as_expired(self):
        with patch("quantumcheck.aws_login.shutil.which", return_value=str(self.config.parent / "aws")), \
                patch("quantumcheck.aws_login._noninteractive_cli") as login:
            login.return_value.communicate.return_value = (b"", b"(NoRegion): You must specify a region. secret")
            login.return_value.returncode = 1
            code, text, err = call("aws", "--login-only")
            self.assertEqual(code, 2)
            self.assertIn("region missing", err)
            self.assertNotIn("secret", text + err)
            self.assertNotIn("expired", err)

    def test_named_missing_profile_is_not_substituted(self):
        code, out, err = call("aws", "--login-only", "--profile", "does-not-exist")
        self.assertEqual(code, 2)
        self.assertIn("profile was not found", err)
        self.assertNotIn("verified", out)
