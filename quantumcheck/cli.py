"""QuantumCheck Community. Run aws for a read-only review or aws --demo for an offline example."""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

from . import __version__
from .collect import collect, inspect, loads, summary as collect_summary
from .costs import GIB, MIB, USD_PER_100K_DATA_EVENTS, estimate
from .engine import LEVELS, review
from .examples import cases
from .report import render

BUNDLE_LIMIT = 64 * 1024 * 1024
REQUIRED = {"scope", "plan", "objects", "logs"}
OPTIONAL = {"receipts", "sources", "synthetic"}
ERRORS = (EOFError, ValueError, OSError, KeyError, TypeError, AttributeError, OverflowError, RecursionError)


def read_json(path, limit=BUNDLE_LIMIT):
    with Path(path).open("rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Input too large")
    return loads(raw)


def load(path):
    """Read a local bundle and refuse anything that is not shaped like one."""
    bundle = read_json(path)
    if (not isinstance(bundle, dict) or not REQUIRED <= set(bundle)
            or not set(bundle) <= REQUIRED | OPTIONAL):
        raise ValueError("Unexpected input layout")
    return bundle


def run(bundle, level):
    return review(level, bundle["scope"], bundle["plan"], bundle["objects"], bundle["logs"],
                  bundle.get("receipts"))


def write_cases(stream):
    """Write one row per shipped case with the decision at each level."""
    w = csv.writer(stream, lineterminator="\n")
    w.writerow(["Case", "Hybrid events", "Upload events", "Classical", "Unknown", "Uploads due",
                "Uploads linked", "Parts matched", "Parts in object", "Level 1", "Level 2",
                "Level 3", "Level 2 reasons", "Reasons added at level 3"])
    for name, bundle in cases().items():
        one, two, three = (run(bundle, level) for level in (1, 2, 3))
        w.writerow([name, one["hybrid"], one["observed"], one["classical"], one["unknown"],
                    two["planned"], two["linked"],
                    sum(j["parts_matched"] for j in two["jobs"]),
                    sum(j["parts_in_object"] for j in two["jobs"]),
                    one["decision"], two["decision"], three["decision"],
                    " | ".join(two["reasons"]),
                    " | ".join(r for r in three["reasons"] if r not in two["reasons"])])


def parser():
    p = argparse.ArgumentParser(prog="quantumcheck", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    from .community_cli import add_commands
    add_commands(sub)
    level = dict(type=int, choices=sorted(LEVELS), required=True,
                 help="1 observed encryption, 2 corroborated coverage, 3 request-level "
                      "verification. There is no default.")

    sub.add_parser("cases", help="Summarize every fictional case at all three levels")
    c = sub.add_parser("case", help="Report on one fictional case")
    c.add_argument("name")
    c.add_argument("--level", **level)
    e = sub.add_parser("example", help="Print the input bundle of one fictional case")
    e.add_argument("name")

    r = sub.add_parser("review", help="Review a local bundle")
    r.add_argument("bundle", type=Path)
    r.add_argument("--level", **level)

    g = sub.add_parser("collect", help="Build a bundle from local log files and object answers")
    selection = g.add_mutually_exclusive_group(required=True)
    selection.add_argument("--plan", type=Path)
    selection.add_argument("--all-s3", action="store_true",
                           help="Use all S3 events in a pre-scoped log directory for level 1")
    g.add_argument("--logs", type=Path, required=True, help="Folder of CloudTrail log files")
    g.add_argument("--objects", type=Path, help="Folder of <run>.json object answers")
    g.add_argument("--receipts", type=Path, help="JSON list of client receipts, for level 3")
    g.add_argument("--scope", type=Path, help="JSON object of reviewer confirmations")
    g.add_argument("--out", type=Path, required=True)

    i = sub.add_parser("inspect", help="Count the operations, key exchanges and fields in a bundle")
    i.add_argument("bundle", type=Path)

    t = sub.add_parser("report", help="Write a review report from a local bundle")
    t.add_argument("bundle", type=Path)
    t.add_argument("--level", **level)
    t.add_argument("--organization", "--customer", required=True,
                   help="Organization or research group receiving the report")
    t.add_argument("--reviewer", "--provider", required=True,
                   help="Person or team preparing the report")
    t.add_argument("--prepared", help="Report date, YYYY-MM-DD. Defaults to today.")
    t.add_argument("--format", choices=("md", "html"), default="md")
    t.add_argument("--sample", action="store_true", help="Mark the report as a fictional sample")

    k = sub.add_parser("cost", help="Estimate the monthly CloudTrail data event charge")
    size = k.add_mutually_exclusive_group(required=True)
    size.add_argument("--size-mib", type=float)
    size.add_argument("--size-gib", type=float)
    k.add_argument("--runs", type=int, default=30, help="Uploads per month")
    k.add_argument("--part-mib", type=float, default=8)
    k.add_argument("--threshold-mib", type=float, default=8)
    k.add_argument("--other-events", type=int, default=0, help="Other logged events per run")
    k.add_argument("--usd-per-100k", type=float, default=USD_PER_100K_DATA_EVENTS)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    if args.command in ("aws", "owner", "schedule"):
        from .community_cli import execute
        return execute(args)
    try:
        if args.command == "cases":
            write_cases(sys.stdout)
            return 0
        if args.command == "example":
            print(json.dumps(cases()[args.name], indent=2))
            return 0
        if args.command == "case":
            print(json.dumps(run(cases()[args.name], args.level), indent=2))
            return 0
        if args.command == "review":
            result = run(load(args.bundle), args.level)
            print(json.dumps(result, indent=2))
            return int(result["decision"] == "HOLD")
        if args.command == "collect":
            bundle = collect(
                read_json(args.plan) if args.plan else None, args.logs, args.objects,
                read_json(args.receipts) if args.receipts else None,
                read_json(args.scope) if args.scope else None)
            data = json.dumps(bundle, indent=1).encode()
            if len(data) > BUNDLE_LIMIT:
                raise ValueError("Bundle too large")
            with open(args.out, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
                f.write(data)
            print(collect_summary(bundle), file=sys.stderr)
            return 0
        if args.command == "inspect":
            print(json.dumps(inspect(load(args.bundle)), indent=2))
            return 0
        if args.command == "report":
            bundle = load(args.bundle)
            print(render(bundle, run(bundle, args.level), args.organization, args.reviewer,
                         args.prepared, args.format, args.sample), end="")
            return 0
        size = args.size_mib * MIB if args.size_mib is not None else args.size_gib * GIB
        print(json.dumps(estimate(
            int(size), args.runs, int(args.part_mib * MIB), int(args.threshold_mib * MIB),
            args.usd_per_100k, args.other_events), indent=2))
        return 0
    except FileExistsError:
        print("Output already exists. Use a new path to preserve the evidence.", file=sys.stderr)
        return 2
    except ERRORS:
        print("REVIEW ERROR. Check the case name, the input files and their layout. No decision.",
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
