"""Regression tests using fictional inputs only."""
import io
import json
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from quantumcheck.cli import main, run
from quantumcheck.collect import collect, loads, object_facts
from quantumcheck.examples import build, cases, OLD
from quantumcheck.report import render


def answer():
    return {"LastModified": "2026-12-10T02:10:00+00:00",
            "ETag": "example", "ObjectSize": 12000000}


def collect_local(b, obj, extra_log=None):
    with TemporaryDirectory() as path:
        logs, objects = Path(path)/"logs", Path(path)/"objects"
        logs.mkdir()
        objects.mkdir()
        (logs/"upload.json").write_text(json.dumps({"Records": b["logs"]}), encoding="utf-8")
        if extra_log is not None:
            (logs/"another.json").write_text(json.dumps(extra_log), encoding="utf-8")
        (objects/"job-1.json").write_text(json.dumps(obj), encoding="utf-8")
        return collect(b["plan"], logs, objects, b["receipts"], b["scope"])


class ReviewChecks(unittest.TestCase):
    def require_review(self, b, obj, levels=(2, 3), extra_log=None):
        for level in levels:
            with self.subTest(level=level):
                try:
                    collected = collect_local(b, obj, extra_log)
                    result = run(collected, level)
                except ValueError:
                    # Rejecting inconsistent input with no decision is acceptable.
                    continue
                self.assertEqual(result["decision"], "HOLD",
                                 "Unexpected approval at level " + str(level))

    def test_01_clean_control(self):
        b = collect_local(build(), answer())
        for level in (1, 2, 3):
            self.assertEqual(run(b, level)["decision"], "SUPPORTED")

    def test_02_conflicting_complete_object_part_list(self):
        b = build(parts=(1, 2, 4))
        obj = dict(answer(), ETag="example-3", VersionId="test-version", ObjectParts={
            "TotalPartsCount": 3, "IsTruncated": False,
            "Parts": [{"PartNumber": i, "Size": size} for i, size in
                      ((1, 5500000), (2, 5500000), (3, 1000000))]})
        self.require_review(b, obj)

    def test_03_classical_write_identifiable_by_resource_arn(self):
        b = build()
        j = b["plan"][0]
        other = deepcopy(b["logs"][0])
        other.pop("requestParameters")
        other.update(eventID="another-event", requestID="another-request",
                     tlsDetails=OLD.copy(), resources=[{
                         "type": "AWS::S3::Object",
                         "ARN": "arn:aws:s3:::" + j["bucket"] + "/" + j["key"]}])
        b["logs"].append(other)
        self.require_review(b, answer(), (1, 2, 3))

    def test_04_malformed_log_file_is_not_a_digest(self):
        self.require_review(build(), answer(), extra_log={"Records": "unavailable"})

    def test_05_date_alone_does_not_prove_single_put(self):
        self.require_review(build(), {"LastModified": answer()["LastModified"]})

    def test_06_do_not_infer_consecutive_part_numbers(self):
        b = cases()["M12"]  # part numbers 1, 5 and 14
        del b["logs"][2]    # remove exactly the event for part 5
        for level in (2, 3):
            with self.subTest(level=level):
                result = run(b, level)
                self.assertEqual(result["decision"], "HOLD")
                parts = result["jobs"][0]["review_parts"]
                allowed = [] if level == 2 else [5]
                self.assertEqual(parts, allowed)

    def test_07_excluded_receipts_do_not_decide_level_2(self):
        b = build()
        previous = run(b, 2)
        b["receipts"].append(dict(b["receipts"][0], run="separate-run", request="other"))
        self.assertEqual(run(b, 3)["decision"], "HOLD")
        self.assertEqual(run(b, 2)["decision"], previous["decision"])

    def test_08_level_1_does_not_borrow_unchecked_dates(self):
        b = build()
        b["logs"][0]["eventTime"] = "2024-01-01T02:10:00Z"
        md = render(b, run(b, 1), "Sample", "Reviewer", prepared="2026-12-20")
        self.assertFalse(any("Review period" in line and "2026-12-10" in line
                             for line in md.splitlines()))

    def test_09_examples_automatically_carry_sample_notice(self):
        with TemporaryDirectory() as path:
            file = Path(path)/"input.json"
            stream = io.StringIO()
            with redirect_stdout(stream):
                self.assertEqual(main(["example", "M01"]), 0)
            file.write_text(stream.getvalue(), encoding="utf-8")
            stream = io.StringIO()
            with redirect_stdout(stream):
                code = main(["report", str(file), "--level", "2", "--customer", "Example",
                             "--provider", "Reviewer"])
            self.assertEqual(code, 0)
            self.assertTrue("SAMPLE" in stream.getvalue().upper(), "Example needs a SAMPLE label")

    def test_10_custody_hold_is_distinct_from_a_full_assurance(self):
        b = cases()["M09"]
        r = run(b, 2)
        self.assertEqual(r["decision"], "HOLD")
        md = render(b, r, "Example", "Reviewer")
        self.assertFalse("1 of 1 scheduled uploads fully accounted for" in md)


    def test_11_logged_completion_conflicts_with_parts(self):
        b = build(parts=(1, 2, 4))
        b["logs"][-1]["requestParameters"]["CompleteMultipartUpload"] = {
            "Part": [{"PartNumber": n, "ETag": f'"example-{n}"'} for n in (1, 2, 3)]}
        # No object-level list supplied. The conflicting information is in the event.
        obj = dict(answer(), ETag="example-3", ObjectParts={"TotalPartsCount": 3})
        self.require_review(b, obj)

    def test_12_single_put_time_inconsistent_with_object(self):
        b = build()
        # Only one upload occurred in the supplied log at 02:10. The object metadata
        # says 02:50 on the same day, within the schedule but 40 minutes apart.
        obj = dict(answer(), LastModified="2026-12-10T02:50:00+00:00")
        self.require_review(b, obj)


class PreviewChecks(unittest.TestCase):
    def test_logs_only_collection(self):
        b = build()
        with TemporaryDirectory() as root:
            path = Path(root) / "trail.json"
            path.write_text(json.dumps({"Records": b["logs"]}))
            result = collect(None, root)
            self.assertEqual(run(result, 1)["decision"], "SUPPORTED")
            self.assertIn("no schedule", run(result, 2)["reasons"])
            self.assertEqual(result["sources"]["selection"], "all S3")
            with self.assertRaises(ValueError):
                collect([], root)

    def test_no_unsupported_claim_in_json(self):
        self.assertIsNone(run(cases()["M02"], 2)["claim"])

    def test_object_manifest_is_not_an_identity_assertion(self):
        b = collect_local(build(), dict(answer(), VersionId="v1"))
        source = b["sources"]["objects"][0]
        self.assertFalse(source["target_in_answer"])
        self.assertEqual(source["version"], "v1")
        self.assertEqual(len(source["sha256"]), 64)
        with self.assertRaises(ValueError):
            collect_local(build(), dict(answer(), Key="a/different/key"))

    def test_truncated_or_invalid_lists(self):
        for fields in ({"IsTruncated": True}, {"PartNumberMarker": 1},
                       {"Parts": [{"PartNumber": 1}]},
                       {"Parts": [{"PartNumber": 1}, {"PartNumber": 1}]}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                object_facts("test", dict(answer(), ETag="abc-2",
                                          ObjectParts=dict(fields, TotalPartsCount=2)))

    def test_match_versions(self):
        b = collect_local(build(), dict(answer(), VersionId="v1"))
        b["logs"][0]["responseElements"] = {"x-amz-version-id": "v1"}
        self.assertEqual(run(b, 2)["decision"], "SUPPORTED")
        b["objects"][0]["version"] = "v2"
        self.assertIn("object version conflict", run(b, 2)["reasons"])

    def test_explicit_sparse_object_list(self):
        b = build(parts=(1, 5, 14))
        obj = dict(answer(), ETag="example-3", ObjectParts={"TotalPartsCount": 3,
                   "Parts": [{"PartNumber": n} for n in (1, 5, 14)]})
        data = collect_local(b, obj)
        self.assertEqual(run(data, 2)["decision"], "SUPPORTED")
        del data["logs"][2]
        self.assertEqual(run(data, 2)["jobs"][0]["review_parts"], [5])

    def test_malformed_and_singleton_completion(self):
        b = build(parts=(4,))
        params = b["logs"][-1]["requestParameters"]
        params["CompleteMultipartUpload"] = {"Part": {"PartNumber": 4.0}}
        self.assertEqual(run(b, 2)["decision"], "SUPPORTED")
        params["CompleteMultipartUpload"] = {"Part": []}
        self.assertIn("invalid completion evidence", run(b, 2)["reasons"])

    def test_unknown_write_destination(self):
        b = build()
        b["logs"].append(dict(b["logs"][0], eventID="e2", requestID="r2",
                              requestParameters=None))
        observed = collect_local(b, answer())
        self.assertEqual(observed["sources"]["unresolved"], 1)
        self.assertIn("unresolved destination", run(observed, 1)["reasons"])

    def test_duplicate_json_keys_are_rejected(self):
        with self.assertRaises(ValueError):
            loads(b'{"Records": [], "Records": []}')

    def test_log_dates_for_level_one(self):
        b = build()
        b["logs"][0]["eventTime"] = "2024-06-01T01:02:03Z"
        self.assertIn("2024-06-01T01:02:03Z", render(b, run(b, 1), "Example", "Reviewer"))


if __name__ == "__main__":
    unittest.main()
