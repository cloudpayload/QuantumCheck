"""Checks of the cost arithmetic."""
import unittest

from quantumcheck.costs import GIB, MIB, estimate, requests_per_upload, table


class Costs(unittest.TestCase):
    def test_requests_follow_the_default_transfer_rules(self):
        self.assertEqual(requests_per_upload(5 * MIB), (1, 0))  # below the threshold: one PutObject
        self.assertEqual(requests_per_upload(8 * MIB), (3, 1))
        self.assertEqual(requests_per_upload(8 * MIB + 1), (4, 2))
        self.assertEqual(requests_per_upload(GIB), (130, 128))
        # 100 GiB would need 12,800 parts of 8 MiB, so the part size doubles once.
        self.assertEqual(requests_per_upload(100 * GIB), (6402, 6400))
        self.assertEqual(requests_per_upload(1024 * GIB), (8194, 8192))
        self.assertEqual(requests_per_upload(GIB, part_bytes=64 * MIB, threshold_bytes=64 * MIB),
                         (18, 16))

    def test_monthly_charge(self):
        e = estimate(10 * GIB)
        self.assertEqual((e["parts"], e["requests_per_run"], e["events_per_month"]),
                         (1280, 1282, 38460))
        self.assertAlmostEqual(e["usd_per_month"], 0.03846)
        self.assertAlmostEqual(estimate(10 * GIB, runs_per_month=1)["usd_per_month"], 0.001282)
        self.assertAlmostEqual(estimate(GIB, usd_per_100k=0.2)["usd_per_month"], 0.0078)
        self.assertEqual(estimate(GIB, other_events_per_run=10)["events_per_month"], 4200)
        self.assertEqual(len(table()), 5)

    def test_bad_input(self):
        for call in (lambda: estimate(0), lambda: estimate(GIB, runs_per_month=0),
                     lambda: estimate(GIB, usd_per_100k=-1), lambda: requests_per_upload(GIB, 0)):
            with self.assertRaises(ValueError):
                call()


if __name__ == "__main__":
    unittest.main()
