"""Offline replay of the two-upload pilot, using fictional inputs throughout.

Run from the repository root with python3 -m examples.pilot_replay.
Only the shape of the pilot is reproduced. No AWS access or private logs are used.
"""
import gzip
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from quantumcheck.cli import run
from quantumcheck.collect import collect
from quantumcheck.engine import PART
from quantumcheck.examples import OLD, build


def scenarios():
    """Change one record at a time while holding the plan and object facts fixed."""
    single = build()
    multi = build(parts=range(1, 33))
    # build() numbers each fixture from one. Give the single request its own IDs.
    job = single["plan"][0]
    job.update(run="single", key="example/single.bin")
    put = single["logs"][0]
    put.update(eventID="single-event", requestID="single-request")
    put["requestParameters"]["key"] = job["key"]
    plan = [job, multi["plan"][0]]
    records = [put] + multi["logs"]

    # S3 reports a count independently of how many part events reach the reviewer.
    modified = put["eventTime"]
    answers = [
        dict(LastModified=modified, ObjectSize=1 << 20, ETag="example"),
        dict(LastModified=modified, ObjectSize=256 << 20, ETag="example-32",
             ObjectParts={"TotalPartsCount": 32}),
    ]
    index = next(i for i, event in enumerate(records) if event["eventName"] == PART)
    missing = deepcopy(records)
    del missing[index]
    classical = deepcopy(records)
    classical[index]["tlsDetails"] = OLD.copy()

    with TemporaryDirectory() as temp:
        logs, objects = Path(temp) / "logs", Path(temp) / "objects"
        logs.mkdir()
        objects.mkdir()
        for item, answer in zip(plan, answers):
            (objects / (item["run"] + ".json")).write_text(json.dumps(answer), encoding="utf-8")
        bundles = {}
        for name, events in (("Baseline", records), ("Missing event", missing),
                             ("Classical part", classical)):
            payload = json.dumps({"Records": events}).encode("utf-8")
            (logs / "events.json.gz").write_bytes(gzip.compress(payload, mtime=0))
            # No client receipts. Leave all five reviewer confirmations unset.
            bundle = collect(plan, logs, objects)
            bundle["synthetic"] = True
            bundles[name] = bundle
        return bundles


def main():
    print("Synthetic replay of two scheduled uploads. No AWS connection.")
    print("Case            Hybrid   Parts   Jobs   Level 1     Level 2")
    for name, bundle in scenarios().items():
        one, two = run(bundle, 1), run(bundle, 2)
        hybrid = "{hybrid}/{observed}".format(**one)
        parts = "{parts_matched}/{parts_in_object}".format(**two["jobs"][1])
        jobs = "{linked}/{planned}".format(**two)
        print(f"{name:<16}{hybrid:<9}{parts:<8}{jobs:<7}{one['decision']:<12}{two['decision']}")
        for reason in two["jobs"][1]["reasons"]:
            print(f'  The multipart check flagged "{reason}".')
    print("Parts = matched / reported by S3. Jobs = linked / scheduled.")
    print("All Level 2 decisions stay on hold because five reviewer checks are unconfirmed.")


if __name__ == "__main__":
    main()
