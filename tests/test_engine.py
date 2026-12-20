"""Offline checks of the review engine. All schedules, receipts and log events are fictional."""
import json
import random
import unittest
from copy import deepcopy

from quantumcheck.engine import GATES, LEVELS, REASONS, review
from quantumcheck.examples import OLD, build, cases, read_event

# Expected decision at levels 1, 2 and 3. S is SUPPORTED, H is HOLD.
EXPECTED = {
    "C01": "HHH", "C02": "SSS", "C03": "SHH", "C04": "SSS", "C05": "SHH", "C06": "SSH",
    "C07": "SHH", "C08": "SHH", "C09": "HHH", "C10": "HHH", "C11": "SHH", "C12": "SHH",
    "M01": "SSS", "M02": "SHH", "M03": "HHH", "M04": "SSH", "M05": "SSH", "M06": "SHH",
    "M07": "SSH", "M08": "HHH", "M09": "SHH", "M10": "SHH", "M11": "HHH", "M12": "SSS",
    "M13": "SHH", "M14": "SHH", "M15": "SHH", "M16": "SSS",
}
WORDS = {"S": "SUPPORTED", "H": "HOLD"}


def run(b, level, receipts=True):
    return review(level, b["scope"], b["plan"], b["objects"], b["logs"],
                  b["receipts"] if receipts else None)


class Levels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = cases()

    def hold(self, b, level, reason=None):
        r = run(b, level)
        self.assertEqual(r["decision"], "HOLD", r["reasons"])
        if reason:
            self.assertIn(reason, r["reasons"])
        return r

    def test_every_case_at_every_level_and_in_any_input_order(self):
        self.assertEqual(set(self.samples), set(EXPECTED))
        for name, b in self.samples.items():
            for level in LEVELS:
                with self.subTest(case=name, level=level):
                    report = run(b, level)
                    self.assertEqual(report["decision"], WORDS[EXPECTED[name][level - 1]])
                    shuffled = dict(b, logs=b["logs"][::-1], receipts=b["receipts"][::-1],
                                    objects=b["objects"][::-1])
                    self.assertEqual(report, run(shuffled, level))

    def test_a_higher_level_never_passes_what_a_lower_level_holds(self):
        for name, b in self.samples.items():
            one, two, three = (run(b, level)["decision"] for level in LEVELS)
            with self.subTest(case=name):
                if three == "SUPPORTED":
                    self.assertEqual(two, "SUPPORTED")
                if two == "SUPPORTED":
                    self.assertEqual(one, "SUPPORTED")

    def test_missing_evidence_is_never_downgraded(self):
        b = self.samples["M01"]
        r = run(b, 3, receipts=False)
        self.assertEqual((r["decision"], r["level"], r["linked"], r["coverage"]),
                         ("HOLD", 3, 0, "not established"))
        self.assertIn("level 3 requires client receipts", r["reasons"])
        r = review(3, b["scope"], b["plan"], b["objects"], b["logs"], [])
        self.assertEqual(r["decision"], "HOLD")
        self.assertIn("missing receipt", r["reasons"])
        r = review(2, b["scope"], b["plan"], [], b["logs"])
        self.assertEqual((r["decision"], r["coverage"]), ("HOLD", "not established"))
        self.assertIn("object facts missing", r["reasons"])
        r = review(2, b["scope"], [], [], b["logs"])
        self.assertIn("no schedule", r["reasons"])
        self.assertEqual(r["decision"], "HOLD")
        r = review(1, {}, [], [], [])
        self.assertEqual((r["decision"], r["reasons"]), ("HOLD", ["no upload events observed"]))

    def test_the_level_must_be_chosen(self):
        b = self.samples["M01"]
        for level in (0, 4, "2", 2.0, True, None):
            with self.subTest(level=level), self.assertRaises(ValueError):
                review(level, b["scope"], b["plan"], b["objects"], b["logs"])

    def test_coverage_is_claimed_only_when_established(self):
        for name, b in self.samples.items():
            one = run(b, 1)
            self.assertEqual((one["coverage"], one["planned"], one["linked"], one["jobs"]),
                             ("not assessed", None, None, []))
            for level in (2, 3):
                r = run(b, level)
                with self.subTest(case=name, level=level):
                    self.assertEqual(r["coverage"] == "established", r["decision"] == "SUPPORTED")
                    if r["decision"] == "SUPPORTED":
                        self.assertEqual(r["linked"], r["planned"])
                        self.assertGreater(r["planned"], 0)

    def test_unused_evidence_is_named(self):
        b = self.samples["M01"]
        self.assertEqual(run(b, 1)["not_evaluated"],
                         ["schedule", "object facts", "client receipts"])
        self.assertEqual(run(b, 2)["not_evaluated"], ["client receipts"])
        self.assertEqual(run(b, 2, receipts=False)["not_evaluated"], [])
        self.assertEqual(run(b, 3)["not_evaluated"], [])

    def test_level_one_passes_where_coverage_is_missing(self):
        # Eight hybrid events. Ten uploads were due.
        b = self.samples["C03"]
        one, two = run(b, 1), run(b, 2)
        self.assertEqual((one["decision"], one["hybrid"], one["observed"]), ("SUPPORTED", 8, 8))
        self.assertEqual((two["decision"], two["linked"], two["planned"]), ("HOLD", 8, 10))
        self.assertEqual([j["position"] for j in two["jobs"] if not j["linked"]], [9, 10])

    def test_a_repeat_can_hide_a_gap_when_totals_match(self):
        r = self.hold(self.samples["C05"], 2, "upload repeated")
        self.assertEqual((r["hybrid"], r["observed"], r["linked"], r["planned"]), (8, 8, 6, 8))
        self.assertEqual([j["position"] for j in r["jobs"] if not j["linked"]], [7, 8])
        self.assertIn("object facts missing", r["jobs"][7]["reasons"])

    def test_every_individual_record_is_needed(self):
        for name in ("C04", "M01"):
            b = self.samples[name]
            for key, level in (("logs", 2), ("objects", 2), ("receipts", 3)):
                for i in range(len(b[key])):
                    with self.subTest(case=name, source=key, position=i):
                        self.hold(dict(b, **{key: b[key][:i] + b[key][i + 1:]}), level)

    def test_missing_part_and_missing_completion_are_different(self):
        a, b = (self.hold(self.samples[n], 2) for n in ("M02", "M10"))
        for r in (a, b):
            self.assertEqual((r["hybrid"], r["observed"], r["linked"]), (33, 33, 0))
        self.assertEqual(a["jobs"][0]["review_parts"], [])
        self.assertEqual(a["jobs"][0]["parts_matched"], 31)
        self.assertEqual(b["jobs"][0]["parts_matched"], 32)
        self.assertEqual(a["jobs"][0]["review_steps"][0]["operation"], "UploadPart")
        self.assertEqual(b["jobs"][0]["review_steps"][0]["operation"], "CompleteMultipartUpload")

    def test_equal_counts_can_hide_a_repeated_part(self):
        for name in ("M06", "M13"):
            r = self.hold(self.samples[name], 2, "part repeated")
            self.assertEqual((r["hybrid"], r["observed"]), (34, 34))
            self.assertEqual(r["jobs"][0]["review_parts"], [16])
            self.assertEqual(r["jobs"][0]["parts_matched"], 30)
        # Only the receipts show that in M06 the log and the uploader disagree.
        self.assertIn("part number conflict", run(self.samples["M06"], 3)["reasons"])
        self.assertNotIn("part number conflict", run(self.samples["M13"], 3)["reasons"])

    def test_the_object_exposes_what_receipts_and_log_both_miss(self):
        clean, short = self.samples["M01"], self.samples["M14"]
        self.assertEqual(clean["logs"], short["logs"])
        self.assertEqual(clean["receipts"], short["receipts"])
        self.assertEqual(run(clean, 3)["decision"], "SUPPORTED")
        r = self.hold(short, 2, "part event missing")
        self.assertEqual((r["hybrid"], r["observed"]), (34, 34))
        self.assertEqual((r["jobs"][0]["parts_matched"], r["jobs"][0]["parts_in_object"]), (32, 33))
        self.hold(short, 3, "completion list differs from the object's part count")

    def test_a_replaced_object_is_not_the_scheduled_upload(self):
        self.hold(self.samples["M15"], 2, "object modified outside the window")
        b = build()
        b["objects"][0]["parts"] = 3
        self.hold(b, 2, "start event missing")
        b = build(parts=(1, 2))
        b["objects"][0]["parts"] = 0
        self.hold(b, 2, "unexpected multipart operation")

    def test_reads_are_counted_and_do_not_decide_the_upload(self):
        r = run(self.samples["M16"], 2)
        self.assertEqual((r["decision"], r["observed"], r["hybrid"]), ("SUPPORTED", 34, 34))
        self.assertEqual(r["reads"], dict(hybrid=0, classical=1, unknown=0))
        self.assertEqual(r["notes"], ["classical read observed"])
        b = build(parts=(1, 2))
        for name, minute in (("HeadObject", "20"), ("ListParts", "21"),
                             ("GetObjectAttributes", "22")):
            b["logs"].append(read_event(b, b["logs"][0]["tlsDetails"], name, minute))
        late = read_event(b, b["logs"][0]["tlsDetails"], "GetObject", "30")
        late["eventTime"] = "2026-12-12T09:00:00Z"  # a read long after the window
        b["logs"].append(late)
        r = run(b, 3)
        self.assertEqual((r["decision"], r["reads"]["hybrid"], r["notes"]), ("SUPPORTED", 4, []))

    def test_other_writes_to_the_destination_hold(self):
        for name in ("AbortMultipartUpload", "DeleteObject", "CopyObject", "UploadPartCopy"):
            b = build(parts=(1, 2))
            extra = read_event(b, b["logs"][0]["tlsDetails"], name, "30")
            extra["readOnly"] = False
            b["logs"].append(extra)
            with self.subTest(operation=name):
                r = self.hold(b, 2, "unexpected operation")
                self.assertEqual(r["other_events"], 1)
        b = build()
        late = deepcopy(b["logs"][0])
        late.update(eventID="late", requestID="late", eventTime="2026-12-10T05:00:00Z")
        b["logs"].append(late)
        self.hold(b, 2, "event outside the schedule")

    def test_role_sessions_and_other_callers(self):
        b = build(2, (1, 2))
        names = {e["userIdentity"]["arn"] for e in b["logs"]}
        self.assertEqual(len(names), 2)  # one session name per run, one role behind both
        self.assertEqual(run(b, 3)["decision"], "SUPPORTED")
        for e in b["logs"]:
            e["userIdentity"]["sessionContext"]["sessionIssuer"]["arn"] += "-other"
        r = self.hold(b, 2, "unexpected principal")
        self.assertEqual(sum(j["parts_matched"] for j in r["jobs"]), 0)
        b = build()
        b["plan"][0]["principal"] = b["logs"][0]["userIdentity"]["arn"]  # exact session ARN
        self.assertEqual(run(b, 2)["decision"], "SUPPORTED")
        b = build()
        user = "arn:aws:iam::000000000000:user/example"
        b["plan"][0]["principal"] = user
        b["logs"][0]["userIdentity"] = dict(type="IAMUser", arn=user)
        self.assertEqual(run(b, 2)["decision"], "SUPPORTED")
        b["logs"][0]["userIdentity"]["type"] = "Root"
        self.hold(b, 2, "unsupported caller")

    def test_small_clock_differences_are_tolerated(self):
        b = build(parts=(1, 2))
        b["logs"][1]["eventTime"] = "2026-12-10T02:10:03Z"  # three seconds after completion
        self.assertEqual(run(b, 2)["decision"], "SUPPORTED")
        # Events are ordered start, part 1, part 2, completion, all at 02:10:10.
        for index, moved_to, why in ((1, "02:10:30Z", "a part 20 seconds after completion"),
                                     (1, "02:09:50Z", "a part 20 seconds before the start"),
                                     (0, "02:10:40Z", "the start 30 seconds after completion")):
            b = build(parts=(1, 2))
            for e in b["logs"]:
                e["eventTime"] = "2026-12-10T02:10:10Z"
            b["logs"][index]["eventTime"] = "2026-12-10T" + moved_to
            with self.subTest(why=why):
                self.hold(b, 2, "inconsistent operation times")

    def test_a_missing_completion_receipt_does_not_blame_every_part(self):
        b = deepcopy(self.samples["M01"])
        del b["receipts"][-1]
        r = self.hold(b, 3, "completion list unavailable")
        self.assertIn("missing receipt", r["reasons"])
        self.assertEqual((r["jobs"][0]["parts_matched"], r["jobs"][0]["review_parts"]), (32, []))
        b = deepcopy(self.samples["M01"])
        del b["receipts"][0]
        r = self.hold(b, 3, "missing receipt")
        self.assertEqual(r["jobs"][0]["parts_matched"], 32)

    def test_inconsistent_schedule_or_wrong_request(self):
        for key, value in [("principal", "out"), ("start", "2026-12-10T02:30:00Z"),
                           ("end", "2026-12-10T02:05:00Z"), ("key", "other"),
                           ("bucket", "other"), ("account", "other"), ("region", "other")]:
            b = build()
            b["plan"][0][key] = value
            with self.subTest(plan=key):
                self.hold(b, 2)
        for key, value in [("eventName", "UploadPart"), ("eventType", "Other"),
                           ("eventCategory", "Other"), ("eventSource", "other"),
                           ("errorCode", "Failure"), ("errorMessage", "x"), ("readOnly", True),
                           ("eventID", ""), ("eventTime", "2026-12-10T03:00:00Z"),
                           ("eventTime", "yesterday"), ("requestParameters", "bad"),
                           ("recipientAccountId", "1"), ("awsRegion", "eu-west-1")]:
            b = build()
            b["logs"][0][key] = value
            with self.subTest(event=key):
                self.hold(b, 2)
        for key, value in [("requestID", None),
                           ("responseElements", {"x-amz-request-id": "other"}),
                           ("responseElements", "bad")]:
            b = build()
            b["logs"][0][key] = value
            with self.subTest(event=key):
                self.assertEqual(run(b, 2)["decision"], "SUPPORTED")  # level 2 does not use it
                self.hold(b, 3)

    def test_exact_redelivery_versus_conflict(self):
        b = build()
        b["logs"].append(deepcopy(b["logs"][0]))
        self.assertEqual((run(b, 3)["observed"], run(b, 3)["decision"]), (1, "SUPPORTED"))
        b["logs"][1]["tlsDetails"] = OLD
        for level in LEVELS:
            r = self.hold(b, level, "conflicting event ID")
            self.assertEqual(r["classical"], 1)
        self.assertEqual(run(b, 2)["linked"], 0)

    def test_unknowns_and_service_calls(self):
        for group in (None, "Other", "X25519", [], "x25519mlkem768"):
            b = build()
            b["logs"][0]["tlsDetails"]["keyExchange"] = group
            for level in LEVELS:
                self.hold(b, level, "unknown observed")
        b = build()
        b["logs"][0]["tlsDetails"]["tlsVersion"] = "TLSv1.2"
        self.hold(b, 1, "unknown observed")
        b = build()
        b["logs"][0]["userIdentity"]["invokedBy"] = "service"
        self.hold(b, 1, "unknown observed")
        self.hold(b, 2, "unsupported caller")

    def test_handled_aws_hybrid_groups(self):
        b = build()
        b["logs"][0]["tlsDetails"]["keyExchange"] = "SecP256r1MLKEM768"
        self.assertEqual(run(b, 3)["decision"], "SUPPORTED")

    def test_missing_or_nonboolean_confirmation_never_passes(self):
        for key in GATES:
            for level in (2, 3):
                b = build()
                del b["scope"][key]
                self.hold(b, level, GATES[key])
                b["scope"][key] = "true"
                self.hold(b, level, GATES[key])
                b["scope"][key] = 1
                self.hold(b, level, GATES[key])

    def test_two_jobs_and_shared_ids(self):
        b = build(2, [1, 4])
        self.assertEqual(run(b, 3)["decision"], "SUPPORTED")
        for r in b["receipts"]:
            r["upload"] = "shared"
        self.hold(b, 3, "ambiguous upload ID")
        self.hold(self.samples["C06"], 3, "ambiguous or missing request ID")
        b = build(2, [1, 4])
        for e in b["logs"][5:]:  # the second run claims the first run's upload session
            e["requestParameters"]["uploadId"] = "upload-job-1"
        r = self.hold(b, 2, "upload ID missing or not unique")
        self.assertEqual(r["linked"], 0)
        b = build(2, [1, 4])
        b["logs"][2]["requestParameters"]["uploadId"] = "other-session"
        r = self.hold(b, 2, "upload ID missing or not unique")
        self.assertEqual(r["linked"], 1)

    def test_parts_and_the_completion_list(self):
        b = build(parts=(1, 2))
        b["receipts"][-1]["parts"].pop()
        self.hold(b, 3, "completion list differs from the object's part count")
        b = build(parts=(1, 2))
        b["receipts"][-1]["parts"] = [[2, '"example-2"'], [1, '"example-1"']]
        self.hold(b, 3, "completion list unavailable")
        b = build(parts=(1, 2))
        del b["receipts"][2]
        del b["logs"][2]
        r = self.hold(b, 3, "missing receipt")
        self.assertIn("part event missing", r["reasons"])
        b = build(parts=(1, 2))
        b["logs"][1]["requestParameters"]["uploadId"] = "wrong"
        self.hold(b, 3, "upload ID conflict")
        b = build(parts=(1, 2))
        del b["logs"][1]["requestParameters"]["partNumber"]
        self.hold(b, 2, "part number not logged")
        b = build(parts=(1, 2))
        b["logs"].append(dict(deepcopy(b["logs"][1]), eventID="x", requestID="x"))
        b["logs"][-1]["requestParameters"]["partNumber"] = "3"
        self.hold(b, 2, "more parts than the object holds")

    def test_malformed_inputs_are_errors_not_decisions(self):
        for change in (lambda b: b["plan"].append(b["plan"][0]),
                       lambda b: b["plan"].append(dict(b["plan"][0], run="again")),
                       lambda b: b["plan"][0].update(start="2026-12-10 02:00"),
                       lambda b: b["plan"][0].update(end=b["plan"][0]["start"]),
                       lambda b: b["plan"][0].update(key=" "),
                       lambda b: b["objects"].append(b["objects"][0]),
                       lambda b: b["objects"][0].update(parts=True),
                       lambda b: b["objects"][0].update(parts=-1),
                       lambda b: b["objects"][0].update(parts=10001),
                       lambda b: b["objects"][0].update(modified="2026-12-10"),
                       lambda b: b["objects"][0].pop("modified")):
            b = build()
            change(b)
            with self.assertRaises((ValueError, KeyError)):
                run(b, 2)
        b = build()
        for bad in (dict(scope=[]), dict(plan={}), dict(logs=None), dict(objects="x")):
            with self.assertRaises(ValueError):
                run(dict(b, **bad), 2)
        with self.assertRaises(ValueError):
            review(2, b["scope"], b["plan"], b["objects"], b["logs"], {})

    def test_same_destination_on_different_nights_is_fine_but_overlap_is_not(self):
        b = build(2)
        for part in (b["plan"], b["receipts"]):
            for item in part:
                item["key"] = "archive/latest.bin"
        for e in b["logs"]:
            e["requestParameters"]["key"] = "archive/latest.bin"
        self.assertEqual(run(b, 3)["decision"], "SUPPORTED")
        b["plan"][1].update(start=b["plan"][0]["start"], end=b["plan"][0]["end"])
        with self.assertRaises(ValueError):
            run(b, 2)

    def test_report_includes_no_input_identifiers(self):
        for name in ("M02", "C05", "M13"):
            for level in LEVELS:
                output = json.dumps(run(self.samples[name], level))
                for value in ("example-bucket", "archive/", "synthetic-0", "job-", "000000000000",
                              "upload-job", "ExampleUploader", "session-"):
                    self.assertNotIn(value, output)

    def test_only_known_reasons_are_reported(self):
        seen = set()
        for b in self.samples.values():
            for level in LEVELS:
                r = run(b, level)
                seen.update(r["reasons"])
                for job in r["jobs"]:
                    seen.update(job["reasons"])
        self.assertLessEqual(seen, set(REASONS))
        self.assertEqual(len(REASONS), len(set(REASONS)))

    def test_single_field_changes_are_noticed(self):
        """Change one field at a time. Only fields with no bearing on the claim may survive."""
        harmless = {("logs", "eventID"), ("logs", "userIdentity.arn"),
                    ("logs", "userIdentity.sessionContext.sessionIssuer.type"),
                    ("logs", "readOnly")}

        def leaves(d, path=()):
            for k, v in d.items():
                if isinstance(v, dict):
                    yield from leaves(v, path + (k,))
                else:
                    yield path + (k,)

        tried = 0
        for name in ("C04", "M01"):
            base = self.samples[name]
            for source in ("plan", "objects", "logs", "receipts"):
                size = len(base[source])
                for index in sorted({0, 5, 17, size - 1} & set(range(size))):
                    for path in leaves(base[source][index]):
                        b = deepcopy(base)
                        target = b[source][index]
                        for k in path[:-1]:
                            target = target[k]
                        target[path[-1]] = "MUTATED"
                        tried += 1
                        try:
                            decision = run(b, 3)["decision"]
                        except (ValueError, KeyError, TypeError, AttributeError):
                            continue
                        if decision == "SUPPORTED":
                            with self.subTest(case=name, source=source, field=".".join(path)):
                                self.assertIn((source, ".".join(path)), harmless)
        self.assertGreater(tried, 150)

    def test_random_loss_or_repetition_of_events_never_passes(self):
        rng = random.Random(20261220)
        for name in ("C04", "M01", "M12"):
            base = self.samples[name]
            for _ in range(150):
                b = deepcopy(base)
                if rng.random() < 0.5:
                    drop = rng.sample(range(len(b["logs"])), rng.randint(1, 3))
                    for i in sorted(drop, reverse=True):
                        del b["logs"][i]
                else:
                    again = deepcopy(rng.choice(b["logs"]))
                    again.update(eventID=f"again-{_}", requestID=f"again-{_}")
                    b["logs"].append(again)
                for level in (2, 3):
                    self.assertEqual(run(b, level)["decision"], "HOLD")

    def test_damaged_evidence_passes_only_when_the_damage_cancels_out(self):
        """Apply one to three random harmful changes. A pass must mean nothing really changed."""
        rng = random.Random(7)
        other = dict(type="AssumedRole", arn="arn:aws:sts::000000000000:assumed-role/Other/s",
                     sessionContext=dict(sessionIssuer=dict(
                         type="Role", arn="arn:aws:iam::000000000000:role/Other")))

        def harm(b):
            logs = b["logs"]
            if not logs:
                return
            e = rng.choice(logs)
            parts = [x for x in logs if x["eventName"] == "UploadPart"]
            change = rng.choice(["drop", "repeat", "classical", "no tls", "renumber", "session",
                                 "role", "late", "key", "error", "object parts", "object time",
                                 "service"])
            if change == "drop":
                logs.remove(e)
            elif change == "repeat":
                again = f"again-{rng.random()}"
                logs.append(dict(deepcopy(e), eventID=again, requestID=again))
            elif change == "classical":
                e["tlsDetails"] = dict(OLD)
            elif change == "no tls":
                e.pop("tlsDetails", None)
            elif change == "renumber" and len(parts) > 1:
                first, second = rng.sample(parts, 2)
                first["requestParameters"]["partNumber"] = second["requestParameters"]["partNumber"]
            elif change == "session" and parts:
                rng.choice(parts)["requestParameters"]["uploadId"] = "another-session"
            elif change == "role":
                e["userIdentity"] = deepcopy(other)
            elif change == "late":
                e["eventTime"] = "2026-12-30T09:00:00Z"
            elif change == "key":
                e["requestParameters"] = dict(e["requestParameters"], key="elsewhere.bin")
            elif change == "error":
                e["errorCode"] = "SlowDown"
            elif change == "object parts":
                rng.choice(b["objects"])["parts"] += 2
            elif change == "object time":
                rng.choice(b["objects"])["modified"] = "2026-12-30T09:00:00Z"
            elif change == "service":
                e["userIdentity"] = {"type": "AWSService", "invokedBy": "example"}

        def substance(b, with_ids):
            skip = () if with_ids else ("eventID", "requestID")  # level 2 does not use these
            events = sorted(json.dumps({k: v for k, v in e.items() if k not in skip},
                                       sort_keys=True) for e in b["logs"])
            return events, b["objects"]

        held = 0
        for _ in range(1500):
            name = rng.choice(["C02", "C04", "M01", "M12"])
            b = deepcopy(self.samples[name])
            for _ in range(rng.randint(1, 3)):
                harm(b)
            for level in (2, 3):
                if run(b, level)["decision"] == "HOLD":
                    held += 1
                else:
                    self.assertEqual(substance(b, level == 3),
                                     substance(self.samples[name], level == 3))
        # Some changes do not apply to a case, for example renumbering a part of a single
        # PutObject, and some cancel each other out. Nearly all of the rest must hold.
        self.assertGreater(held, 2700)


if __name__ == "__main__":
    unittest.main()
