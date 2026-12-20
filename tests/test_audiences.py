"""Check the public business walkthrough and the research comparisons against the CLI."""
import io
import json
import re
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from quantumcheck import __version__
from quantumcheck.cli import main, run
from quantumcheck.examples import cases

ROOT = Path(__file__).resolve().parents[1]


class AudienceExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = cases()

    def test_ten_nights_report(self):
        report = (ROOT / "samples/scheduled_uploads.md").read_text(encoding="utf-8")
        for phrase in ("8 of 10 scheduled uploads", "8 of 8 recorded upload requests",
                       "job-9 (2026-12-18)", "job-10 (2026-12-19)", "Internal IT",
                       "Compare the job history", "HOLD.", "SAMPLE."):
            self.assertIn(phrase, report)
        self.assertEqual([j["position"] for j in run(self.data["C03"], 2)["jobs"]
                          if not j["linked"]], [9, 10])

    def test_identical_log_different_coverage(self):
        ten, eight = self.data["C03"], self.data["C04"]
        self.assertEqual(ten["logs"], eight["logs"])
        self.assertEqual(run(ten, 1), run(eight, 1))
        for bundle, count, decision in ((ten, 10, "HOLD"), (eight, 8, "SUPPORTED")):
            result = run(bundle, 2)
            self.assertEqual((result["linked"], result["planned"], result["decision"]),
                             (8, count, decision))

    def test_research_pairs_change_only_the_specified_inputs(self):
        control = self.data["M01"]
        for case, changed in (("M14", {"objects"}), ("M04", {"receipts"}),
                              ("M09", {"scope"}), ("M13", {"receipts", "logs"})):
            variant = self.data[case]
            with self.subTest(case=case):
                self.assertEqual(set(variant), set(control))
                self.assertEqual({k for k in control if control[k] != variant[k]}, changed)
                self.assertEqual(run(control, 1), run(variant, 1))

    def test_published_research_results(self):
        page = (ROOT / "samples/research_comparison.md").read_text(encoding="utf-8")
        self.assertIn("QuantumCheck " + __version__, page)
        rows = [line.strip("|").split("|") for line in page.splitlines()
                if re.match(r"^\| [CM][0-9]{2} \|", line)]
        self.assertEqual([row[0].strip() for row in rows],
                         ["C03", "C04", "M01", "M14", "M04", "M09", "M13"])
        for row in rows:
            name, _, hybrid, scheduled, *decisions = [cell.strip() for cell in row]
            results = [run(self.data[name], level) for level in (1, 2, 3)]
            with self.subTest(case=name):
                self.assertEqual(hybrid, "{hybrid}/{observed}".format(**results[0]))
                self.assertEqual(scheduled, "{linked}/{planned}".format(**results[1]))
                self.assertEqual(decisions, [r["decision"] for r in results])

    def test_report_flag_compatibility(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "trial.json"
            path.write_text(json.dumps(self.data["C03"]), encoding="utf-8")
            outputs = []
            for org, reviewer in (("--customer", "--provider"), ("--organization", "--reviewer")):
                out = io.StringIO()
                with redirect_stdout(out):
                    result = main(["report", str(path), "--level", "2", org, "Test Lab",
                                   reviewer, "Research Team", "--prepared", "2026-12-20"])
                self.assertEqual(result, 0)
                self.assertIn("Prepared for | Test Lab", out.getvalue())
                self.assertIn("Prepared by | Research Team", out.getvalue())
                outputs.append(out.getvalue())
            self.assertEqual(outputs[0], outputs[1])


if __name__ == "__main__":
    unittest.main()
