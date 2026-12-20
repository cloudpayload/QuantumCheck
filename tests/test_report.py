"""Checks that the customer report never says more than the review found."""
import html
import unittest

from quantumcheck.engine import LEVELS, REASONS, review
from quantumcheck.examples import cases
from quantumcheck.report import HEADLINE, PLAIN, render


def run(b, level):
    return review(level, b["scope"], b["plan"], b["objects"], b["logs"], b["receipts"])


class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = cases()

    def text(self, name, level, fmt="md", **options):
        b = self.samples[name]
        return render(b, run(b, level), "Example Manufacturing", "Example Managed Services",
                      "2026-12-20", fmt, **options)

    def test_every_reason_has_plain_wording(self):
        self.assertEqual(set(PLAIN), set(REASONS))
        for finding, step in PLAIN.values():
            self.assertTrue(finding.endswith(".") and step.endswith("."))

    def test_every_case_renders_and_never_overstates(self):
        for name, b in self.samples.items():
            for level in LEVELS:
                result = run(b, level)
                for fmt in ("md", "html"):
                    out = self.text(name, level, fmt)
                    shown = html.escape if fmt == "html" else str
                    with self.subTest(case=name, level=level, fmt=fmt):
                        self.assertIn(f"{level} of 3", out)
                        if level == 1:
                            self.assertIn("Not assessed at this level", out)
                            self.assertNotIn("Established for every scheduled upload", out)
                            self.assertNotIn("fully accounted for", out)
                        if result["decision"] == "HOLD":
                            self.assertIn("We cannot confirm this yet", out)
                            self.assertIn("Keep your backups running", out)
                            self.assertNotIn("Established for every scheduled upload", out)
                            for headline in HEADLINE.values():
                                self.assertNotIn(shown(headline), out)
                        else:
                            self.assertIn(shown(HEADLINE[level]), out)
                            self.assertNotIn("We cannot confirm", out)
                        self.assertEqual("Established for every scheduled upload" in out,
                                         level >= 2 and result["decision"] == "SUPPORTED")

    def test_hold_report_names_the_run_the_place_and_the_next_step(self):
        out = self.text("M02", 2)
        for expected in ("| job-1 (2026-12-10) | Part upload |", "A part upload has no log record",
                         "Retrieve the missing log record", "33 of 33", "0 of 1",
                         "Supplied, not evaluated at this level", "Not established",
                         "We cannot confirm this yet. 1 finding needs review."):
            self.assertIn(expected, out)
        self.assertEqual(self.levels(out), [
            ("Supported", "33 of 33 recorded upload requests used hybrid key exchange."),
            ("Open", "0 of 1 scheduled uploads matched the technical checks."), ("Not requested", "")])
        out = self.text("C05", 2)
        self.assertIn("| job-7 (2026-12-16) | Upload request | This object was uploaded more "
                      "than once", out)
        self.assertIn("| job-8 (2026-12-17) | Whole upload | Amazon S3 object facts are missing",
                      out)
        self.assertIn("6 of 8", out)
        self.assertIn("3 findings need review", out)
        self.assertIn("We have not confirmed that the schedule", self.text("M09", 2))

    def levels(self, out):
        """Return (result, basis) from the three rows of the level table."""
        rows = [line.split(" | ") for line in out.splitlines()
                if line.startswith(("| 1. ", "| 2. ", "| 3. "))]
        self.assertEqual(len(rows), 3)
        return [(row[2], row[3].rstrip(" |")) for row in rows]

    def test_each_level_is_reported_on_its_own_line(self):
        # C03: observed passes, coverage does not.
        self.assertEqual(self.levels(self.text("C03", 3)), [
            ("Supported", "8 of 8 recorded upload requests used hybrid key exchange."),
            ("Open", "8 of 10 scheduled uploads matched the technical checks."),
            ("Open", "8 of 10 scheduled uploads matched the technical checks.")])
        # M04: coverage passes, receipts do not.
        self.assertEqual([r for r, _ in self.levels(self.text("M04", 3))],
                         ["Supported", "Supported", "Open"])
        out = self.text("M01", 1)
        self.assertEqual([r for r, _ in self.levels(out)],
                         ["Supported", "Not requested", "Not requested"])
        self.assertIn("No statement about uploads missing from the log", out)
        self.assertIn("Not assessed at this level", out)

    def test_evidence_table_states_what_was_and_was_not_used(self):
        one, three = self.text("M01", 1), self.text("M01", 3)
        self.assertEqual(one.count("Supplied, not evaluated at this level"), 3)
        self.assertNotIn("not evaluated", three)
        b = dict(self.samples["M01"])
        del b["receipts"]
        result = review(3, b["scope"], b["plan"], b["objects"], b["logs"])
        out = render(b, result, "C", "P", "2026-12-20")
        self.assertIn("| Uploader receipts | Upload operator | Not supplied |", out)
        self.assertIn("Level 3 was requested, but no uploader receipts were supplied", out)

    def test_reads_and_sample_banner_and_escaping(self):
        self.assertIn("1 over a classical connection", self.text("M16", 2))
        self.assertIn("Reads are outside the upload claim", self.text("M16", 2))
        self.assertIn("SAMPLE. Generated from fictional data", self.text("M01", 2, sample=True))
        self.assertIn("SAMPLE", self.text("M01", 2))
        b = self.samples["M01"]
        out = render(b, run(b, 2), "<script>alert(1)</script>", "A & B", "2026-12-20", "html")
        self.assertIn("&lt;script&gt;", out)
        self.assertNotIn("<script>", out)
        self.assertIn("A &amp; B", out)
        self.assertTrue(out.startswith("<!DOCTYPE html>"))
        with self.assertRaises(ValueError):
            render(b, run(b, 2), "C", "P", fmt="pdf")
        with self.assertRaises(ValueError):
            render(b, dict(run(b, 2), reasons=["invented reason"]), "C", "P")


if __name__ == "__main__":
    unittest.main()
