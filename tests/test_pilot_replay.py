"""The hybrid share can stay at 100% even when an upload part loses its evidence."""
import io
import unittest
from contextlib import redirect_stdout

from examples.pilot_replay import main, scenarios
from quantumcheck.cli import run
from quantumcheck.collect import inspect
from quantumcheck.engine import GATES


class PilotReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = scenarios()

    def test_two_linked_jobs_do_not_establish_independent_custody(self):
        bundle = self.cases["Baseline"]
        details = inspect(bundle)
        self.assertEqual(details["operations"], {
            "PutObject": 1, "CreateMultipartUpload": 1, "UploadPart": 32,
            "CompleteMultipartUpload": 1})
        self.assertEqual(details["key_exchange"], {"TLSv1.3 X25519MLKEM768": 35})
        self.assertEqual(details["object_part_counts"], [0, 32])
        self.assertEqual(run(bundle, 1)["decision"], "SUPPORTED")
        two = run(bundle, 2)
        self.assertEqual(two["decision"], "HOLD")
        self.assertEqual((two["linked"], two["planned"]), (2, 2))
        self.assertEqual(two["jobs"][1]["parts_matched"], 32)
        self.assertEqual(set(two["reasons"]), set(GATES.values()))

    def test_controls_keep_the_same_schedule_and_objects(self):
        base = self.cases["Baseline"]
        for name, bundle in self.cases.items():
            with self.subTest(case=name):
                self.assertTrue(bundle["synthetic"])
                self.assertNotIn("receipts", bundle)
                self.assertEqual(bundle["scope"], dict.fromkeys(GATES, False))
                self.assertEqual(bundle["plan"], base["plan"])
                self.assertEqual(bundle["sources"]["objects"], base["sources"]["objects"])

    def test_missing_event_preserves_the_hybrid_share(self):
        bundle = self.cases["Missing event"]
        one, two = run(bundle, 1), run(bundle, 2)
        self.assertEqual((one["hybrid"], one["observed"], one["decision"]), (34, 34, "SUPPORTED"))
        self.assertEqual((two["decision"], two["linked"], two["planned"]), ("HOLD", 1, 2))
        multi = two["jobs"][1]
        self.assertEqual((multi["parts_matched"], multi["parts_in_object"]), (31, 32))
        self.assertEqual(multi["reasons"], ["part event missing"])
        self.assertEqual(multi["review_parts"], [])  # A count alone cannot name the part.

    def test_classical_exchange_affects_both_levels(self):
        bundle = self.cases["Classical part"]
        one, two = run(bundle, 1), run(bundle, 2)
        self.assertEqual((one["hybrid"], one["observed"], one["classical"]), (34, 35, 1))
        self.assertEqual((one["decision"], two["decision"], two["linked"]), ("HOLD", "HOLD", 1))
        multi = two["jobs"][1]
        self.assertEqual((multi["parts_matched"], multi["parts_in_object"]), (31, 32))
        self.assertEqual(multi["reasons"], ["classical exchange"])

    def test_console_identifies_simulations_and_explains_the_gap(self):
        output = io.StringIO()
        with redirect_stdout(output):
            main()
        report = output.getvalue()
        self.assertIn("Synthetic replay", report)
        self.assertIn("part event missing", report)
        self.assertIn("classical exchange", report)
        self.assertIn("Missing event 34/34 31/32 1/2 SUPPORTED HOLD", " ".join(report.split()))


if __name__ == "__main__":
    unittest.main()
