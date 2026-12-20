"""Offline checks of the collector. Log files and object answers are written to a temp folder."""
import gzip
import hashlib
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from quantumcheck.collect import collect, object_facts, summary, utc
from quantumcheck.engine import review
from quantumcheck.examples import build, cases

TRUE = dict(direct=True, same_scope=True, separate_custody=True, settled=True, export_reviewed=True)


def answer(parts, modified="2026-12-10T02:10:00+00:00"):
    """Shape of a saved `aws s3api get-object-attributes` answer."""
    out = {"LastModified": modified, "ETag": "0123abcd" + (f"-{parts}" if parts else ""),
           "ObjectSize": 12345}
    if parts:
        out["ObjectParts"] = {"TotalPartsCount": parts}
    return out


class Collector(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.logs = self.root / "logs" / "AWSLogs" / "000000000000" / "CloudTrail" / "us-east-1"
        self.objects = self.root / "objects"
        self.logs.mkdir(parents=True)
        self.objects.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def write_logs(self, name, records, compress=True):
        path = self.logs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps({"Records": records}).encode()
        path.write_bytes(gzip.compress(data) if compress else data)
        return path

    def review(self, bundle, level):
        return review(level, bundle["scope"], bundle["plan"], bundle["objects"], bundle["logs"],
                      bundle.get("receipts"))

    def test_real_shaped_files_become_a_reviewable_bundle(self):
        b = cases()["M01"]
        other = deepcopy(b["logs"][1])
        other["requestParameters"]["key"] = "someone/else.bin"
        foreign = dict(eventSource="kms.amazonaws.com", eventName="Decrypt")
        first = self.write_logs("2026/12/10/a.json.gz", b["logs"][:20] + [other])
        self.write_logs("2026/12/10/b.json", b["logs"][20:] + [foreign], compress=False)
        (self.logs / "digest.json").write_text(json.dumps({"digestStartTime": "x"}))
        (self.logs / "notes.txt").write_text("ignored")
        (self.objects / "job-1.json").write_text(json.dumps(answer(32)))

        bundle = collect(b["plan"], self.root / "logs", self.objects, scope=TRUE)
        self.assertEqual(self.review(bundle, 2)["decision"], "SUPPORTED")
        self.assertEqual(bundle["logs"], b["logs"])
        self.assertEqual(bundle["objects"], b["objects"])
        s = bundle["sources"]
        self.assertEqual((s["events_kept"], s["events_other_destinations"], s["events_not_s3"],
                          s["files_skipped"], s["objects_missing"]), (34, 1, 1, 1, []))
        self.assertEqual([f["file"] for f in s["files"]],
                         ["AWSLogs/000000000000/CloudTrail/us-east-1/2026/12/10/a.json.gz",
                          "AWSLogs/000000000000/CloudTrail/us-east-1/2026/12/10/b.json"])
        self.assertEqual(s["files"][0]["sha256"], hashlib.sha256(first.read_bytes()).hexdigest())
        self.assertEqual((s["files"][0]["records"], s["files"][0]["kept"]), (21, 20))
        self.assertNotIn("receipts", bundle)
        self.assertIn("events kept for scheduled destinations: 34", summary(bundle))
        self.assertNotIn("example-bucket", summary(bundle))
        # Level 3 was not made possible by collecting. It still needs receipts.
        self.assertIn("level 3 requires client receipts", self.review(bundle, 3)["reasons"])
        with_receipts = collect(b["plan"], self.root / "logs", self.objects, b["receipts"], TRUE)
        self.assertEqual(self.review(with_receipts, 3)["decision"], "SUPPORTED")

    def test_nothing_is_confirmed_or_assumed_on_the_reviewers_behalf(self):
        b = cases()["C04"]
        self.write_logs("all.json.gz", b["logs"])
        for job in b["plan"][:-1]:
            (self.objects / f"{job['run']}.json").write_text(json.dumps(answer(0, job["start"])))
        bundle = collect(b["plan"], self.root / "logs", self.objects)
        self.assertEqual(set(bundle["scope"].values()), {False})
        self.assertEqual(bundle["sources"]["objects_missing"], ["job-8"])
        r = self.review(bundle, 2)
        self.assertEqual(r["decision"], "HOLD")
        self.assertIn("custody unconfirmed", r["reasons"])
        self.assertIn("object facts missing", r["reasons"])
        self.assertEqual(self.review(bundle, 1)["decision"], "SUPPORTED")  # observed only
        no_objects = collect(b["plan"], self.root / "logs", scope=TRUE)
        self.assertEqual(len(no_objects["sources"]["objects_missing"]), 8)
        self.assertEqual(self.review(no_objects, 2)["decision"], "HOLD")

    def test_events_are_never_filtered_by_outcome_time_or_key_exchange(self):
        b = build()
        classical = deepcopy(b["logs"][0])
        classical.update(eventID="c", requestID="c",
                         tlsDetails={"tlsVersion": "TLSv1.3", "keyExchange": "x25519"})
        failed = deepcopy(b["logs"][0])
        failed.update(eventID="f", requestID="f", errorCode="SlowDown")
        later = deepcopy(b["logs"][0])
        later.update(eventID="l", requestID="l", eventTime="2026-12-11T09:00:00Z")
        self.write_logs("x.json.gz", b["logs"] + [classical, failed, later])
        (self.objects / "job-1.json").write_text(json.dumps(answer(0)))
        bundle = collect(b["plan"], self.root / "logs", self.objects, scope=TRUE)
        self.assertEqual(len(bundle["logs"]), 4)
        reasons = self.review(bundle, 2)["reasons"]
        for expected in ("classical observed", "failed or inconsistent event",
                         "event outside the schedule", "upload repeated"):
            self.assertIn(expected, reasons)

    def test_object_answers(self):
        self.assertEqual(object_facts("r", answer(32)),
                         dict(run="r", parts=32, modified="2026-12-10T02:10:00Z"))
        self.assertEqual(object_facts("r", answer(0))["parts"], 0)
        head = {"LastModified": "Thu, 10 Dec 2026 02:10:00 GMT", "ETag": '"0123-3"',
                "PartsCount": 3}
        self.assertEqual(object_facts("r", head),
                         dict(run="r", parts=3, modified="2026-12-10T02:10:00Z"))
        for bad in (dict(answer(32), ObjectParts={"TotalPartsCount": 31}),  # ETag says 32
                    {"LastModified": "2026-12-10T02:10:00Z", "ETag": "0123-5"},  # no part count
                    dict(answer(0), LastModified="2026-12-10T02:10:00"),  # no time zone
                    dict(answer(0), LastModified=None), dict(answer(0), LastModified="soon"),
                    dict(answer(3), ObjectParts={"TotalPartsCount": "3"}), [], None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                object_facts("r", bad)

    def test_time_forms(self):
        for value in ("2026-12-10T02:10:00Z", "2026-12-10T02:10:00+00:00",
                      "2026-12-09T20:10:00-06:00", "2026-12-10T02:10:00.000Z",
                      "Thu, 10 Dec 2026 02:10:00 GMT"):
            self.assertEqual(utc(value), "2026-12-10T02:10:00Z")

    def test_untrustworthy_input_is_refused(self):
        b = build()
        self.write_logs("x.json.gz", b["logs"])
        for scope in (dict(TRUE, direct="yes"), dict(direct=True), dict(TRUE, extra=True), []):
            with self.assertRaises(ValueError):
                collect(b["plan"], self.root / "logs", self.objects, scope=scope)
        with self.assertRaises(ValueError):
            collect(b["plan"], self.root / "logs", self.objects, receipts={})
        with self.assertRaises(ValueError):
            collect([dict(b["plan"][0], run="../escape")], self.root / "logs", self.objects)
        with self.assertRaises(ValueError):
            collect("plan", self.root / "logs")
        (self.logs / "broken.json.gz").write_bytes(b"not gzip")
        with self.assertRaises(OSError):
            collect(b["plan"], self.root / "logs")


if __name__ == "__main__":
    unittest.main()
