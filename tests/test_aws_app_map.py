"""Local CSV and simulated identity checks. No AWS SDK or account required."""
import csv
from pathlib import Path
import tempfile
import unittest

from quantumcheck.aws_app_map import load_app_map, match_app
from quantumcheck.aws_app_map import InputError

ACCOUNT = "000000000000"
OTHER = "111111111111"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/Backups/Nightly"
USER = f"arn:aws:iam::{ACCOUNT}:user/Finance/Reporter"
HEADER = ["application", "owner", "priority", "principal", "bucket"]
BACKUP = ["Overnight backup", "IT service", "high", ROLE, "sample-backups"]
PAYROLL = ["Payroll, daily", "People & Culture", "normal", USER, ""]


def assumed():
    return {"type": "AssumedRole", "accountId": ACCOUNT,
            "arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/Nightly/transfer",
            "sessionContext": {"sessionIssuer": {"type": "Role", "accountId": ACCOUNT, "arn": ROLE}}}


class AppMapTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name, "internal.csv")

    def save(self, *rows, header=HEADER):
        with self.file.open("w", encoding="utf-8-sig", newline="") as target:
            writer = csv.writer(target)
            writer.writerow(header)
            writer.writerows(rows)
        return load_app_map(self.file, ACCOUNT)

    def test_small_owner_map_role_and_user(self):
        result = self.save(BACKUP, PAYROLL)
        self.assertEqual(result[0], {"name": "Overnight backup", "owner": "IT service",
                                     "priority": "high", "principal": ROLE, "bucket": "sample-backups"})
        self.assertEqual(result[1]["name"], "Payroll, daily")
        self.assertEqual(match_app(assumed(), "sample-backups", result, ACCOUNT), 0)
        self.assertIsNone(match_app(assumed(), "different-bucket", result, ACCOUNT))
        user = {"type": "IAMUser", "arn": USER, "accountId": ACCOUNT}
        self.assertEqual(match_app(user, "sample-backups", result, ACCOUNT), 1)
        self.assertEqual(match_app(user, "some-other-bucket", result, ACCOUNT), 1)

    def test_role_can_be_scoped_to_separate_buckets(self):
        result = self.save(BACKUP, ["Café ordering", "Website team", "normal", ROLE, "orders"])
        self.assertEqual(match_app(assumed(), "orders", result, ACCOUNT), 1)
        self.assertIsNone(match_app(assumed(), "missing", result, ACCOUNT))
        self.assertIsNone(match_app(assumed(), "sample-backups", result + result, ACCOUNT))

    def test_overlapping_selectors_and_contradictory_metadata_rejected(self):
        generic = BACKUP[:4] + [""]
        for rows in ((BACKUP, BACKUP), (generic, BACKUP), (BACKUP, generic), (generic, generic),
                     (BACKUP, [BACKUP[0], "Someone else", "normal", USER, ""])):
            with self.subTest(rows=rows), self.assertRaises(InputError):
                self.save(*rows)

    def test_unsafe_or_ambiguous_labels_are_never_echoed(self):
        for value in ("", " ", " =1+1", " +Team", "-Payroll", "@private", "\tPayroll", "＝Formula",
                      "Payroll\nteam", "Payroll\r", "Payroll\u202eTeam", "Payroll\u200bTeam",
                      "person@example.org", "Account " + ACCOUNT, "account 0000-0000-0000",
                      "AKIA" + "X" * 16, "ASIA" + "X" * 16, "x" * 40, "private key", USER, "<admin>"):
            for column in (0, 1):
                row = list(BACKUP)
                row[column] = value
                with self.subTest(value=value, column=column):
                    with self.assertRaises(InputError) as failure:
                        self.save(row)
                    self.assertNotIn(ACCOUNT, str(failure.exception))
                    if value.strip():
                        self.assertNotIn(value, str(failure.exception))

    def test_nul_in_application_or_owner_is_rejected_without_echoing(self):
        # Python 3.10's CSV writer rejects NUL before the reader can inspect it.
        # Write the malformed input directly so every version tests the loader.
        for column in (0, 1):
            with self.subTest(column=column):
                row = list(BACKUP)
                row[column] = "Payroll\x00"
                raw = ",".join(HEADER) + "\r\n" + ",".join(row) + "\r\n"
                self.file.write_bytes(raw.encode("utf-8-sig"))
                with self.assertRaises(InputError) as failure:
                    load_app_map(self.file, ACCOUNT)
                self.assertNotIn("Payroll", str(failure.exception))
                self.assertNotIn(ACCOUNT, str(failure.exception))

    def test_header_row_count_size_encoding_and_file_type(self):
        with self.assertRaises(InputError):
            self.save(BACKUP, header=HEADER[::-1])
        for bad_rows in ((), (BACKUP[:-1],), (BACKUP + ["extra"],), ([],)):
            with self.assertRaises(InputError):
                self.save(*bad_rows)
        with self.assertRaises(InputError):
            self.save(*[BACKUP[:-1] + [f"test-bucket-{i}"] for i in range(201)])
        for raw in (b"\xff\xff", b"x" * (256 * 1024 + 1), b'application,owner,priority,principal,bucket\n"bad'):
            self.file.write_bytes(raw)
            with self.assertRaises(InputError):
                load_app_map(self.file, ACCOUNT)
        for invalid in (self.file.parent, self.file.with_name("secret-name.csv"), None):
            with self.assertRaises(InputError) as error:
                load_app_map(invalid, ACCOUNT)
            self.assertNotIn("secret-name", str(error.exception))

    def test_reject_principal_or_bucket_outside_scope(self):
        for column, values in [
                (2, ("urgent", "", "very high")),
                (3, (ROLE.replace(ACCOUNT, OTHER), USER.replace("aws:", "aws-cn:"), ROLE.replace("role/", "root/"),
                     ROLE + "/*", assumed()["arn"], "some-secret", "", ROLE.replace("Backups", ".."))),
                (4, ("*", "sample/*", "sample..bucket", "127.0.0.1", "sample--x-s3", "s3://bucket"))]:
            for value in values:
                row = list(BACKUP)
                row[column] = value
                with self.subTest(column=column, value=value), self.assertRaises(InputError):
                    self.save(row)
        for invalid in (None, "", 123, OTHER):
            self.save(BACKUP)
            with self.assertRaises(InputError):
                load_app_map(self.file, invalid)

    def test_no_session_guessing_and_no_cross_account_events(self):
        mapping = self.save(BACKUP, PAYROLL)
        wrong_issuer = {"arn": ROLE.replace(ACCOUNT, OTHER)}
        valid = assumed()
        invalid = [None, "not an identity", {}, {"type": "AssumedRole", "arn": valid["arn"]},
                   {"type": "IAMUser", "arn": ROLE}, {"type": "IAMUser", "arn": USER, "accountId": OTHER},
                   {"type": "IAMUser", "arn": USER, "invokedBy": "example.amazonaws.com"},
                   dict(valid, type="AWSService"), dict(valid, invokedBy=None),
                   dict(valid, accountId=OTHER), dict(valid, arn=valid["arn"].replace(ACCOUNT, OTHER)),
                   dict(valid, arn=valid["arn"].replace("Nightly", "SomeoneElse")),
                   dict(valid, arn=ROLE), dict(valid, sessionContext=None),
                   dict(valid, sessionContext={"sessionIssuer": wrong_issuer}),
                   dict(valid, sessionContext={"sessionIssuer": {"type": "User", "arn": ROLE}}),
                   dict(valid, sessionContext={"sessionIssuer": {"accountId": OTHER, "arn": ROLE}})]
        for identity in invalid:
            with self.subTest(identity=identity):
                self.assertIsNone(match_app(identity, "sample-backups", mapping, ACCOUNT))
        for bucket in (None, {}, "", "test/folder"):
            self.assertIsNone(match_app({"type": "IAMUser", "arn": USER}, bucket, mapping, ACCOUNT))
        self.assertIsNone(match_app(valid, "sample-backups", mapping, OTHER))
