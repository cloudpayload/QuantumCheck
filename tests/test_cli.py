"""Checks of the command line: inputs, exit codes and the published sample outputs."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from quantumcheck import __version__
from quantumcheck.cli import load, main
from quantumcheck.examples import build, cases

ROOT = Path(__file__).resolve().parent.parent


def call(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(list(argv))
        except SystemExit as stop:  # argparse refuses the command line
            code = stop.code
    return code, out.getvalue(), err.getvalue()


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def save(self, name, value):
        path = self.root / name
        path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
        return str(path)

    def test_published_results_match_the_code(self):
        code, out, _ = call("cases")
        self.assertEqual(code, 0)
        self.assertEqual(out, (ROOT / "samples" / "results.csv").read_text(encoding="utf-8"))
        self.assertEqual(len(out.splitlines()), len(cases()) + 1)

    def test_published_sample_reports_match_the_code(self):
        for case, level, stem in (("C03", 2, "scheduled_uploads"),
                                  ("M01", 2, "executive_report_supported"),
                                  ("M02", 2, "executive_report_hold")):
            bundle = self.save(f"{case}.json", cases()[case])
            for fmt in ("md", "html"):
                code, out, _ = call("report", bundle, "--level", str(level), "--organization",
                                    "Example Manufacturing Co.", "--reviewer",
                                    "Internal IT", "--prepared", "2026-12-20",
                                    "--format", fmt, "--sample")
                self.assertEqual(code, 0)
                published = (ROOT / "samples" / f"{stem}.{fmt}").read_text(encoding="utf-8")
                self.assertEqual(out, published)

    def test_the_level_has_no_default(self):
        bundle = self.save("b.json", build())
        for argv in (("review", bundle), ("case", "M01"), ("review", bundle, "--level", "4"),
                     ("report", bundle, "--customer", "C", "--provider", "P")):
            code, out, err = call(*argv)
            self.assertEqual((code, out), (2, ""))
            self.assertIn("--level", err)

    def test_review_exit_codes(self):
        for value, level, code in [(build(), "3", 0), (cases()["M02"], "1", 0),
                                   (cases()["M02"], "2", 1), (cases()["M04"], "2", 0),
                                   (cases()["M04"], "3", 1), ('{"a":1, "a":2}', "2", 2),
                                   ("{", "2", 2), ('{"sensitive": NaN}', "2", 2),
                                   (dict(build(), extra=1), "2", 2),
                                   ({k: v for k, v in build().items() if k != "objects"}, "2", 2)]:
            path = self.save("local.json", value)
            got, out, err = call("review", path, "--level", level)
            with self.subTest(level=level, expected=code):
                self.assertEqual(got, code)
                if code == 2:
                    self.assertEqual(out, "")
                    self.assertNotIn("sensitive", err)
                else:
                    self.assertEqual(json.loads(out)["level"], int(level))
        self.assertEqual(call("review", str(self.root / "missing.json"), "--level", "2")[0], 2)
        self.assertEqual(call("case", "NOPE", "--level", "2")[0], 2)

    def test_a_bundle_without_receipts_is_accepted_and_level_three_holds(self):
        bundle = {k: v for k, v in build().items() if k != "receipts"}
        path = self.save("b.json", bundle)
        self.assertEqual(call("review", path, "--level", "2")[0], 0)
        code, out, _ = call("review", path, "--level", "3")
        self.assertEqual(code, 1)
        self.assertIn("level 3 requires client receipts", json.loads(out)["reasons"])
        self.assertEqual(set(load(path)), {"scope", "plan", "objects", "logs"})

    def test_example_round_trip_and_case(self):
        code, out, _ = call("example", "M02")
        self.assertEqual((code, json.loads(out)), (0, cases()["M02"]))
        path = self.save("m02.json", out)
        self.assertEqual(call("review", path, "--level", "2")[0], 1)
        code, out, _ = call("case", "M02", "--level", "2")
        self.assertEqual((code, json.loads(out)["jobs"][0]["review_parts"]), (0, []))

    def test_collect_then_review_from_files(self):
        b = cases()["M01"]
        logs, objects = self.root / "logs", self.root / "objects"
        logs.mkdir()
        objects.mkdir()
        (logs / "x.json").write_text(json.dumps({"Records": b["logs"]}))
        (objects / "job-1.json").write_text(json.dumps(
            {"LastModified": "2026-12-10T02:10:00+00:00", "ETag": "ab-32",
             "ObjectParts": {"TotalPartsCount": 32}}))
        plan, scope = self.save("plan.json", b["plan"]), self.save("scope.json", b["scope"])
        out_path = str(self.root / "bundle.json")
        code, out, err = call("collect", "--plan", plan, "--logs", str(logs), "--objects",
                              str(objects), "--scope", scope, "--out", out_path)
        self.assertEqual((code, out), (0, ""))
        self.assertIn("events kept for scheduled destinations: 34", err)
        self.assertEqual(call("review", out_path, "--level", "2")[0], 0)
        self.assertEqual(call("review", out_path, "--level", "3")[0], 1)
        missing = str(self.root / "missing.json")
        for folders in (("--logs", str(self.root / "nowhere")),
                        ("--logs", str(logs), "--objects", str(self.root / "nowhere"))):
            code, _, _ = call("collect", "--plan", plan, *folders, "--out", missing)
            self.assertEqual(code, 2)  # a folder that is not there is an error, never an empty set
        self.assertFalse(Path(missing).exists())
        empty = self.root / "empty"
        empty.mkdir()
        previous = Path(out_path).read_bytes()
        self.assertEqual(call("collect", "--plan", plan, "--logs", str(empty), "--out", out_path)[0], 2)
        self.assertEqual(Path(out_path).read_bytes(), previous)
        out_path = str(self.root / "empty-bundle.json")
        code, _, _ = call("collect", "--plan", plan, "--logs", str(empty), "--out", out_path)
        self.assertEqual(code, 0)
        self.assertEqual(call("review", out_path, "--level", "1")[0], 1)  # nothing observed: HOLD

    def test_inspect_counts_without_repeating_identifiers(self):
        bundle = cases()["M11"]
        bundle["logs"][0]["userAgent"] = "[aws-cli/2.43.3]"
        code, out, _ = call("inspect", self.save("m11.json", bundle))
        found = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(found["operations"], {"CompleteMultipartUpload": 1,
                                               "CreateMultipartUpload": 1, "UploadPart": 33})
        self.assertEqual(found["key_exchange"], {"TLSv1.3 X25519MLKEM768": 34, "TLSv1.3 x25519": 1})
        self.assertEqual(found["user_agents"], {"None": 34, "[aws-cli/2.43.3]": 1})
        self.assertEqual(found["fields"]["UploadPart events with partNumber"], 33)
        self.assertEqual(found["fields"]["CompleteMultipartUpload events with uploadId"], 1)
        self.assertEqual((found["object_part_counts"], found["receipts"]), ([32], 34))
        for value in ("example-bucket", "archive/", "synthetic-0", "000000000000", "Uploader"):
            self.assertNotIn(value, out)

    def test_cost(self):
        code, out, _ = call("cost", "--size-gib", "10")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["events_per_month"], 38460)
        code, out, _ = call("cost", "--size-mib", "259.1", "--runs", "1")
        self.assertEqual(json.loads(out)["requests_per_run"], 35)
        self.assertEqual(call("cost")[0], 2)
        self.assertEqual(call("cost", "--size-gib", "0")[0], 2)

    def test_version(self):
        code, out, _ = call("--version")
        self.assertEqual((code, out.strip()), (0, __version__))


if __name__ == "__main__":
    unittest.main()
