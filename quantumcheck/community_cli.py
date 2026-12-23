"""Command-line surfaces for the free owner, AWS and schedule reviews."""
import argparse
import json
import os
from datetime import datetime, timezone
from importlib.resources import files
from pathlib import Path
import sys

from . import __version__
from .community import LIFETIMES, plain, summarize, terminal


class _Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error(f"Supply {option_string} only once.")
        setattr(namespace, self.dest, values)


def add_commands(sub):
    aws = sub.add_parser("aws", help="Read-only AWS assessment. Use --demo to try it offline.",
                         allow_abbrev=False)
    mode = aws.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="Fictional data only, no sign-in or network")
    mode.add_argument("--login-only", action="store_true", help="Verify identity without reading resources")
    aws.add_argument("--region", action="append", dest="regions", help="Limit to this region. Repeat if needed.")
    aws.add_argument("--profile", action=_Once, help="Use a specific local AWS profile")
    aws.add_argument("--expect-account", action=_Once, metavar="ID", help="Require this 12-digit AWS account before review")
    aws.add_argument("--app-map", action=_Once, type=Path, help="Optional local CSV of dedicated role or user mappings")
    aws.add_argument("--days", type=int, choices=(1, 7, 30), default=7)
    aws.add_argument("--max-files", type=int, default=120, help="Maximum eligible trail files, 1 to 120")
    aws.add_argument("--retention", choices=list(LIFETIMES), default="unknown",
                     help="Years files must stay private. Can also be selected inside the local report.")
    aws.add_argument("--redact", action="store_true", help="Replace names in all results. Review before sharing.")
    aws.add_argument("--format", choices=("text", "json"), default="text",
                     help="JSON writes to stdout, without HTML unless --out is supplied")
    output = aws.add_mutually_exclusive_group()
    output.add_argument("--out", action=_Once, type=Path, metavar="REPORT.html", help="New local HTML file")
    output.add_argument("--no-html", action="store_true", help="Show results without saving an HTML file")
    owner = sub.add_parser("owner", help="Save the five-question offline self-check for a business owner")
    owner.add_argument("--out", type=Path, metavar="CHECK.html")
    sched = sub.add_parser("schedule", help="Explain a separate local schedule review in plain language")
    sched.add_argument("bundle", type=Path, nargs="?", help="Local evidence bundle from collect")
    sched.add_argument("--demo", action="store_true", help="Use the fictional ten-night schedule")
    sched.add_argument("--level", type=int, choices=[2, 3], default=2)


def _save(path, data, kind):
    if path is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        path = Path(f"QuantumCheck-Community-{kind}-{stamp}.html")
    if path.suffix.lower() != ".html":
        raise ValueError("Use an HTML filename")
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
        f.write(data)
    return plain(path.resolve())


def _schedule(args):
    from .cli import load, run
    from .examples import cases
    if bool(args.bundle) == args.demo:
        print("Choose a local bundle or --demo for the schedule review.", file=sys.stderr)
        return 2
    bundle = cases()["C03"] if args.demo else load(args.bundle)
    result = run(bundle, args.level)
    label = "Fictional schedule" if args.demo or bundle.get("synthetic") else "Local schedule"
    print(f"QuantumCheck Community {__version__} | {label} | Level {args.level}")
    print(f"{result['decision']}  ·  {result['linked']} of {result['planned']} scheduled uploads matched.")
    print(f"Of {result['observed']} recorded upload requests, {result['hybrid']} used extra protection, "
          f"{result['classical']} used standard only and {result['unknown']} were unclear.")
    if result["decision"] == "HOLD":
        jobs = [str(j["position"]) for j in result["jobs"] if j["reasons"] or not j["linked"]]
        if jobs:
            print("Check schedule positions " + ", ".join(jobs) + ".")
        if result["reasons"]:
            print("Evidence to check  ·  " + ", ".join(result["reasons"]))
        if result["classical"]:
            print("Check the transfer software and settings. Retest changes with dummy data.")
        print("Compare the original job history with the backup schedule and file records. "
              "Missing evidence alone does not establish a failed backup.")
    else:
        print("The supplied records support the claim for these uploads only.")
    print("An unrecorded attempt can still escape detection. This is a separate review from AWS sampling.")
    # A fictional walkthrough is a successful demo even when the example decision is HOLD.
    return 0 if args.demo else int(result["decision"] == "HOLD")


def _aws(args):
    from .community_scan import assess, SetupError
    if args.login_only and (args.out or args.retention != "unknown"):
        print("Remove report options when using --login-only.", file=sys.stderr)
        return 2
    if args.out and (args.out.suffix.lower() != ".html" or os.path.lexists(args.out)):
        print("Choose a new .html path. Existing files are never replaced.", file=sys.stderr)
        return 2
    if not args.demo:
        from .bundled import enable_sdk
        try:
            enable_sdk()
        except RuntimeError as exc:
            print(f"No AWS assessment. {exc}", file=sys.stderr)
            return 2
        if not args.login_only:
            print(f"QuantumCheck Community · Read-only AWS review. Checking settings and sampling up to "
                  f"{args.max_files} existing CloudTrail files. AWS request and retrieval charges may apply.",
                  file=sys.stderr, flush=True)
    try:
        facts = assess(demo=args.demo, regions=args.regions, profile=args.profile,
                       expected=args.expect_account, days=args.days, max_files=args.max_files,
                       app_map=args.app_map, login_only=args.login_only)
    except SetupError as exc:
        print(f"No AWS assessment. {exc}", file=sys.stderr)
        if not args.demo:
            print("For a fictional example without AWS, add --demo to the aws command without other options.",
                  file=sys.stderr)
        return 2
    if args.login_only:
        if args.redact:
            facts["account"] = "Account hidden"
        print(json.dumps(facts) if args.format == "json" else
              f"AWS sign-in verified · {facts['account']}. No resources or logs reviewed.")
        return 0
    result = summarize(facts, lifetime=args.retention, redact=args.redact)
    if args.format == "json":
        print(json.dumps(result, indent=2, allow_nan=False))
    else:
        print(terminal(result))
        if args.no_html:
            for row in result["buckets"]:
                log = row["logging"]
                print(f"{row['name']} · {log['reason']} {log['action']}")
            for row in result["unmatched"]:
                print(f"Unmatched · {row['bucket']} · {row['direction']} · {row['method']} · {row['requests']}")
            for issue in result["issues"]:
                print(f"{issue['region']} · {issue['detail']} {issue['action']}")
    if not args.no_html and (args.format == "text" or args.out):
        from .community_html import render
        label = "Demo" if args.demo else ("Masked" if args.redact else "Private")
        path = _save(args.out, render(result).encode("utf-8"), label)
        print(f"{label} report · {path}", file=sys.stderr if args.format == "json" else sys.stdout)
    return 0


def execute(args):
    try:
        if args.command == "owner":
            data = files("quantumcheck").joinpath("owner_check.html").read_bytes()
            print(f"Open this local questionnaire in your browser · {_save(args.out, data, 'Owner')}")
            return 0
        if args.command == "schedule":
            return _schedule(args)
        return _aws(args)
    except FileExistsError:
        print("Output already exists. Choose a new .html filename.", file=sys.stderr)
    except OSError:
        print("Cannot read a required file or write the requested output. Check the path and permissions.",
              file=sys.stderr)
    except KeyboardInterrupt:
        print("Review cancelled.", file=sys.stderr)
        return 130
    except Exception:
        # Do not write exception text or tracebacks that could contain AWS names or paths.
        if args.command == "aws":
            print("The review could not finish. Check your settings, try --login-only, "
                  "then retry with one --region. No complete report was produced.", file=sys.stderr)
        else:
            print("Could not finish the local review. Check the input file and command options.", file=sys.stderr)
    return 2
