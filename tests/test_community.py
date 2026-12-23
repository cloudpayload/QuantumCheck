"""Community output and end-to-end invariants using fictional data only."""
from base64 import b64encode
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from quantumcheck import __version__
from quantumcheck.aws_demo import DemoSession
from quantumcheck.community import PILOT, STATES, classify, summarize, terminal
from quantumcheck.community_html import render
from quantumcheck.community_scan import assess
from quantumcheck.examples import cases
from tests.test_cli import call

NOW = datetime(2026, 12, 20, 20, 10, tzinfo=timezone.utc)


def sample():
    return assess(demo=True, now=NOW)


def changed(mutator):
    client = DemoSession(NOW)
    events = json.loads(gzip.decompress(client.body))["Records"]
    client.body = gzip.compress(json.dumps({"Records": mutator(events)}).encode())
    return assess(session=client, now=NOW)


class OwnerAssessment(unittest.TestCase):
    def test_demo_shows_every_entry_without_a_gate(self):
        view = summarize(sample())
        html = render(view)
        self.assertEqual(view["status"], "action")
        self.assertEqual(view["application_counts"], {"review": 1, "verify": 1, "observed": 1})
        self.assertEqual(view["focus"], "payroll-backup")
        self.assertIn("1 of 2", view["action"])
        self.assertEqual(html.count(PILOT), 1)
        self.assertEqual(html.count("<a "), 1)
        self.assertIn('rel="noopener noreferrer"', html)
        for text in (html, terminal(view)):
            self.assertIn("payroll-backup", text)
            self.assertIn("Photo archive", text)
            self.assertIn("invoice-export", text)
            self.assertLess(text.index("payroll-backup"), text.index(PILOT))
        self.assertIn("example-invoices", html)
        self.assertIn("Logging off", html)
        self.assertNotIn("Boto3", html)

    def test_fully_empty_account_has_incomplete_coverage(self):
        client = DemoSession(NOW)
        client.list_buckets = lambda **kwargs: {"Buckets": []}
        client.list_functions = lambda **kwargs: {"Functions": []}
        client.describe_instances = lambda **kwargs: {"Reservations": []}
        view = summarize(assess(session=client, now=NOW))
        self.assertTrue(view["coverage_limited"])
        self.assertEqual(view["status"], "unknown")
        self.assertIn("No storage locations", render(view))
        self.assertIn("account", view["focus"])

    def test_no_records_does_not_identify_a_software_gap(self):
        view = summarize(changed(lambda _: []))
        self.assertEqual(view["status"], "unknown")
        self.assertIn("logging", view["focus"])
        self.assertEqual(view["application_counts"]["verify"], 3)
        self.assertIn("costs", view["action"])
        self.assertNotIn("ACTION NEEDED", terminal(view))

    def test_download_is_not_counted_as_upload(self):
        data = changed(lambda ev: [dict(ev[0], eventName="GetObject", readOnly=True)])
        view = summarize(data)
        self.assertEqual(view["download_counts"]["classical"], 1)
        self.assertEqual(sum(view["upload_counts"].values()), 0)
        self.assertIn("Downloads · 1 request", render(view))

    def test_unidentified_sender_remains_visible(self):
        def unlinked(events):
            events[0]["userIdentity"]["arn"] = "unattributed"
            return events[:1]
        view = summarize(changed(unlinked))
        self.assertEqual(view["status"], "action")
        self.assertEqual(view["unmatched_requests"], 1)
        self.assertEqual(view["application_counts"]["review"], 0)
        self.assertIn("example-payroll", view["focus"])
        self.assertIn("Sender unconfirmed", render(view))

    def test_sample_without_software_gap_has_no_all_clear(self):
        data = changed(lambda ev: ev[1:])
        view = summarize(data)
        self.assertEqual(view["status"], "partial")
        self.assertTrue(view["coverage_limited"])
        self.assertIn("cannot confirm every backup", view["lead"])
        data["buckets"] = data["buckets"][1:]
        data["applications"] = [a for a in data["applications"] if a["routes"]]
        self.assertEqual(summarize(data)["status"], "observed")
        data["log_sample"]["limit_reached"] = True
        self.assertEqual(summarize(data)["status"], "partial")

    def test_incomplete_evidence_is_explicit(self):
        data = changed(lambda ev: [dict(ev[0], tlsDetails={})])
        self.assertEqual(summarize(data)["status"], "unknown")
        self.assertEqual(summarize(data)["application_counts"]["review"], 0)
        counts = dict(hybrid=0, classical=1, unknown=1)
        self.assertNotIn("only", STATES[classify(counts)].lower())
        self.assertEqual(classify(dict(counts, hybrid=1)), "mixed")
        self.assertEqual(classify(dict(counts, classical=0, hybrid=1)), "unclear")

    def test_missing_completion_or_unverified_app_remains_visible(self):
        data = sample()
        data["failed_completions"] = 1
        data["unmatched_failures"] = 1
        data["inventory_limited"] = True
        view = summarize(data)
        self.assertNotIn("retried", view["action"])
        self.assertEqual(view["delivery"]["items"], ["Sender unconfirmed · 1 failed attempt to finish an upload"])
        self.assertIn("retry history", view["delivery"]["action"])
        self.assertIn("incomplete", terminal(view))
        self.assertIn("Some applications may be missing", render(view))

    def test_mixed_applications_keep_request_and_application_totals_distinct(self):
        facts = changed(lambda ev: ev[:2])
        view = summarize(facts)
        self.assertEqual(view["application_counts"]["observed"], 0)
        self.assertIn("1 request used the added protection", view["lead"])
        self.assertIn("0 applications used extra protection on every sampled request", terminal(view))
        self.assertIn("Apps with extra protection on every sampled request", render(view))
        self.assertNotIn(">Extra protection seen<", render(view))
        self.assertIn("1 application needs review.", terminal(view))
        all_extra = summarize(changed(lambda ev: ev[1:]))
        self.assertIn("2 applications used extra protection on every sampled request", terminal(all_extra))
        self.assertNotIn("need review.", all_extra["pilot_invitation"]["title"])

    def test_delivery_is_separate_from_first_app_and_masked_before_composition(self):
        def retry(ev):
            return ev + [dict(ev[2], eventName="CompleteMultipartUpload", eventID=f"retry{i}",
                              errorCode="InvalidPart") for i in range(3)]
        facts = changed(retry)
        view = summarize(facts)
        self.assertEqual(view["focus"], "payroll-backup")
        self.assertNotIn("retry", view["action"])
        self.assertEqual(view["delivery"]["items"], ["Photo archive · 3 failed attempts to finish an upload"])
        self.assertEqual(view["log_sample"]["requests"], 3)
        for text in (terminal(view), render(view)):
            self.assertIn(view["delivery"]["items"][0], text)
            self.assertNotIn("payroll-backup · 3 failed", text)
            self.assertIn("Check delivery", text)
        masked = summarize(facts, redact=True)
        app = next(a for a in masked["applications"] if a["failed_completions"])
        self.assertIn(app["name"], masked["delivery"]["items"][0])
        self.assertNotIn("Photo archive", render(masked) + terminal(masked) + json.dumps(masked))
        self.assertEqual(view["counts"], masked["counts"])

    def test_completion_totals_and_legacy_facts(self):
        facts = sample()
        facts["failed_completions"] = 2
        with self.assertRaises(ValueError):
            summarize(facts)
        del facts["unmatched_failures"]
        for app in facts["applications"]:
            app.pop("failed_completions")
        self.assertIn("Sender unconfirmed", summarize(facts)["delivery"]["items"][0])
        for bad in (True, -1, 0.5):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                summarize(dict(facts, failed_completions=bad))

    def test_pilot_invitation_is_optional_specific_and_tracks_real_findings(self):
        facts = changed(lambda ev: ev + [dict(ev[2], eventID="two", tlsDetails=ev[0]["tlsDetails"])])
        view = summarize(facts)
        self.assertEqual(view["pilot_invitation"]["title"], "2 applications need review.")
        for text in (terminal(view), render(view)):
            self.assertIn("2 applications need review.", text)
            self.assertIn("upgrades to test", text)
            self.assertIn("unencrypted visits", text)
            self.assertIn("message for your IT provider", text)
            self.assertIn("Join the Advanced Pilot", text)
            self.assertEqual(text.count(PILOT), 1)
            self.assertLess(text.index("invoice-export"), text.index(PILOT))
        no_records = summarize(changed(lambda _: []))
        self.assertIn("records are missing", no_records["pilot_invitation"]["title"])
        self.assertNotIn("0 applications need review", terminal(no_records))

    def test_inconsistent_counts_fail_closed(self):
        for group in ("bucket", "total", "direction", "app", "route"):
            data = sample()
            target = {"bucket": data["buckets"][0]["counts"], "total": data["counts"],
                      "direction": data["download_counts"], "app": data["applications"][0]["counts"],
                      "route": data["applications"][0]["routes"][0]}[group]
            target["requests" if group == "route" else "hybrid"] += 1
            with self.subTest(group=group), self.assertRaises(ValueError):
                summarize(data)

    def test_masking_does_not_leave_labels_in_the_derived_text(self):
        data = sample()
        data["issues"] = [dict(service="AWS", region="selected", detail="private-bucket",
                               action="contact private-owner")]
        original = deepcopy(data)
        view = summarize(data, redact=True)
        text = terminal(view) + render(view) + json.dumps(view)
        for token in ["private-bucket", "private-owner", "payroll-backup", "Photo archive",
                      "invoice-export", "example-", "19:40:00Z"]:
            self.assertNotIn(token, text)
        self.assertEqual(data, original)
        self.assertEqual(view["counts"], original["counts"])

    def test_untrusted_labels_are_never_markup_or_terminal_control_sequences(self):
        data = sample()
        data["applications"][0]["name"] = '<script>alert(1)</script>\x1b[2J\u202e'
        view = summarize(data)
        page = render(view)
        self.assertEqual(page.count("<script>"), 1)
        self.assertIn("&lt;script&gt;", page)
        for x in ("\x1b", "\u202e"):
            self.assertNotIn(x, terminal(view))

    def test_retention_advice_never_changes_evidence(self):
        first, second = summarize(sample()), summarize(sample(), lifetime="10+")
        self.assertNotEqual(first["lifetime_tip"], second["lifetime_tip"])
        for k in ("counts", "status", "applications", "buckets", "issues"):
            self.assertEqual(first[k], second[k])
        self.assertIn('value="10+"', render(second))

    def test_no_remote_resources_and_inline_script_is_pinned(self):
        owner = (Path(__file__).resolve().parents[1] / "quantumcheck/owner_check.html").read_text("utf8")
        for text in (owner, render(summarize(sample()))):
            self.assertIn("default-src 'none'", text)
            self.assertIn(PILOT, text)
            self.assertNotRegex(text, r"<(?:script|img|link|iframe)[^>]+(?:src|href)=")
            scripts = re.findall("<script>(.*?)</script>", text, re.S)
            self.assertEqual(len(scripts), 1)
            expected = b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode()
            self.assertIn("sha256-" + expected, text)
            for name in ("fetch(", "sendBeacon", "XMLHttpRequest", "localStorage"):
                self.assertNotIn(name, scripts[0])


class CommunityCommands(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_no_credentials_or_network_needed_for_offline_entry_points(self):
        report = self.root / "report.html"
        owner = self.root / "owner.html"
        with patch("quantumcheck.bundled.enable_sdk", side_effect=AssertionError), \
                patch("quantumcheck.community_scan.signed_in", side_effect=AssertionError), \
                patch("socket.socket.connect", side_effect=AssertionError):
            for cmd in (["aws", "--demo", "--out", str(report)], ["owner", "--out", str(owner)],
                        ["schedule", "--demo"]):
                self.assertEqual(call(*cmd)[0], 0)
        self.assertIn("Fictional example", report.read_text("utf8"))
        self.assertIn("Owner self-check", owner.read_text("utf8"))
        if os.name != "nt":
            self.assertEqual(report.stat().st_mode & 0o777, 0o600)

    def test_refuse_overwrite_before_aws(self):
        report = self.root / "report.html"
        report.write_text("prior data")
        with patch("quantumcheck.community_scan.assess") as scan:
            self.assertEqual(call("aws", "--out", str(report))[0], 2)
            self.assertEqual(call("aws", "--out", str(self.root / "x.txt"))[0], 2)
            scan.assert_not_called()
        self.assertEqual(report.read_text(), "prior data")

    def test_duplicate_account_selectors_rejected_before_any_reads(self):
        with patch("quantumcheck.community_scan.assess") as scan:
            for option in ("--profile", "--expect-account", "--app-map", "--out"):
                ret, _, err = call("aws", option, "one", option, "two")
                self.assertEqual(ret, 2)
                self.assertIn("only once", err)
            scan.assert_not_called()

    def test_json_and_file_outputs_agree(self):
        target = self.root / "masked.html"
        ret, out, err = call("aws", "--demo", "--format", "json", "--retention", "10+",
                             "--redact", "--out", str(target))
        self.assertEqual(ret, 0)
        doc = json.loads(out)
        self.assertTrue(doc["masked"])
        self.assertEqual(doc["version"], __version__)
        self.assertEqual(doc["lifetime"], "10+")
        self.assertIn(doc["heading"], target.read_text("utf8"))
        self.assertIn(target.name, err)

    def test_read_only_cli_uses_current_session(self):
        args = ("aws", "--profile", "chosen", "--region", "us-east-2", "--max-files", "20",
                "--expect-account", "123456789012", "--format", "json")
        with patch("quantumcheck.bundled.enable_sdk"), \
                patch("quantumcheck.community_scan.assess", return_value=sample()) as scan:
            ret, out, _ = call(*args)
            self.assertEqual(ret, 0)
            self.assertEqual(json.loads(out)["status"], "action")
            self.assertEqual(scan.call_args.kwargs["expected"], "123456789012")
            self.assertEqual(scan.call_args.kwargs["regions"], ["us-east-2"])
            self.assertEqual(scan.call_args.kwargs["profile"], "chosen")

    def test_error_messages_do_not_echo_unexpected_aws_text(self):
        with patch("quantumcheck.bundled.enable_sdk"), \
                patch("quantumcheck.community_scan.assess", side_effect=RuntimeError("sensitive path")):
            ret, out, err = call("aws", "--no-html")
            self.assertEqual(ret, 2)
            self.assertNotIn("sensitive path", out + err)
            self.assertNotIn("ACTION NEEDED", out)

    def test_schedule_demo_and_local_decisions(self):
        ret, out, _ = call("schedule", "--demo")
        self.assertEqual(ret, 0)
        self.assertIn("8 of 10", out)
        self.assertIn("9, 10", out)
        for name, code in [("C03", 1), ("C04", 0), ("M02", 1)]:
            path = self.root / f"{name}.json"
            path.write_text(json.dumps(cases()[name]))
            result, _, _ = call("schedule", str(path))
            self.assertEqual(result, code)
        self.assertEqual(call("schedule")[0], 2)
        self.assertEqual(call("schedule", str(path), "--demo")[0], 2)
