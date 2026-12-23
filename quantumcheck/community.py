"""Community decision rules. Counts refer to sampled S3 requests, never whole files."""
from collections import Counter
from copy import deepcopy
import unicodedata

from . import __version__

PILOT = "https://quantumcheck.regulateaiml.com"
METHODS = ("hybrid", "classical", "unknown")
STATES = {"mixed": "Mixed results", "traditional": "Standard method seen",
          "unclear": "Needs evidence", "unseen": "No match", "hybrid": "Extra on all samples"}
LIFETIMES = {
    "unknown": ("Unsure", "Start with files that must stay private for years, such as payroll or customer records."),
    "under-1": ("Under 1 year", "Confirm that short-lived files really lose their sensitivity. Review long-lived records first."),
    "1-5": ("1 to 5 years", "Check whether archived copies or personal identifiers stay sensitive after you delete the originals."),
    "5-10": ("5 to 10 years", "Put these jobs near the top of your next software review. Ask for a tested update plan."),
    "10+": ("Over 10 years", "Start with these records. Ask for a tested protection plan before the next long-term archive."),
}


def plain(text):
    # Local labels and AWS strings are data. Avoid terminal escapes and direction overrides.
    text = "".join(c if unicodedata.category(c)[0] != "C" else " " for c in str(text))
    return " ".join(text.split())


def clean(value):
    if isinstance(value, str):
        return plain(value)
    if isinstance(value, list):
        return [clean(x) for x in value]
    if isinstance(value, dict):
        return {key: clean(v) for key, v in value.items()}
    return value


def classify(counts):
    if counts["classical"]:
        return "mixed" if counts["hybrid"] else "traditional"
    if counts["unknown"]:
        return "unclear"
    return "hybrid" if counts["hybrid"] else "unseen"


def count(n, noun, plural=None):
    return f"{n:,} {noun if n == 1 else (plural or noun + 's')}"


def describe(c):
    return (f"{c['hybrid']:,} with extra protection, {c['classical']:,} standard only, "
            f"{c['unknown']:,} unclear")


def _validate(scan):
    """Do not present a partial breakdown as if it accounted for every request."""
    def check(c):
        if set(c) != set(METHODS) or any(type(v) is not int or v < 0 for v in c.values()):
            raise ValueError("Invalid request counts")

    # Earlier scans counted failed completion attempts without naming a sender.
    # Keep them separate from successful data requests and never guess an app.
    failed = scan["failed_completions"]
    if type(failed) is not int or failed < 0:
        raise ValueError("Invalid failed completion count")
    for app in scan["applications"]:
        n = app.setdefault("failed_completions", 0)
        if type(n) is not int or n < 0 or (n and app["confidence"] not in ("high", "mapped")):
            raise ValueError("Invalid application completion evidence")
    unassigned = scan.setdefault("unmatched_failures", failed)
    if (type(unassigned) is not int or unassigned < 0 or
            sum(a["failed_completions"] for a in scan["applications"]) + unassigned != failed):
        raise ValueError("Failed completion totals disagree")
    totals = scan["counts"]
    check(totals)
    check(scan["upload_counts"])
    check(scan["download_counts"])
    if sum(totals.values()) != scan["log_sample"]["requests"]:
        raise ValueError("Sample mismatch")
    by_bucket = Counter()
    for b in scan["buckets"]:
        check(b["counts"])
        by_bucket.update(b["counts"])
    by_direction = {"upload": Counter(), "download": Counter()}
    for app in scan["applications"] + [{"routes": scan["unmatched"]}]:
        grouped = Counter()
        for route in app["routes"]:
            n = route["requests"]
            if type(n) is not int or n <= 0 or route["method"] not in METHODS:
                raise ValueError("Invalid route count")
            by_direction[route["direction"]][route["method"]] += n
            grouped[route["method"]] += n
        if "counts" in app:
            check(app["counts"])
            if any(grouped[k] != app["counts"][k] for k in METHODS):
                raise ValueError("Application mismatch")
    for k in METHODS:
        if (totals[k] != by_bucket[k] or
                totals[k] != sum(c[k] for c in by_direction.values()) or
                any(v[k] != scan[d + "_counts"][k] for d, v in by_direction.items())):
            raise ValueError("Evidence totals disagree")


def _mask(scan):
    """Replace source labels before composing recommendations. Keep scope and counts."""
    scan["account"] = "Account hidden"
    names = {b["name"]: f"Location {i}" for i, b in enumerate(scan["buckets"], 1)}
    for b in scan["buckets"]:
        b["name"] = names[b["name"]]
    for i, app in enumerate(scan["applications"], 1):
        app.update(name=f"Application {i}", owner="IT provider")
    for row in scan["applications"] + [{"routes": scan["unmatched"]}]:
        for r in row["routes"]:
            r.update(bucket=names.get(r["bucket"], "Location hidden"), latest="")
    # Coverage text can contain account-specific details. Retain category and geography.
    for warning in scan["issues"]:
        warning.update(detail="A check was incomplete. See the private review for details.",
                       action="Ask IT to confirm the scope and read permissions.")


def _app_advice(app):
    state = app["state"]
    if state == "unseen" and app["failed_completions"]:
        return "We saw an attempt to finish an upload, but no matching data requests. Check the job history with IT."
    if state == "unseen":
        return ("Confirm which job ran and when. No request was attributed to it."
                if app["confidence"] == "medium" else
                "Check whether this application moves files to or from S3. If so, match its last run to a log entry.")
    if state == "unclear":
        return "Ask for the original transfer record and check how the connection started before choosing an update."
    if state == "hybrid":
        return "Confirm this is the job you meant to check. These requests alone give no reason to upgrade."
    first = ("Compare the software and connection settings behind both results."
             if state == "mixed" else "Check whether the sending or receiving software supports post-quantum protection.")
    return first + " Test any change with dummy data and check the new records."


def _pilot_invitation(groups, requests, status):
    """Explain the next decision without implying that a site was checked here."""
    if groups["review"]:
        title = f"{count(groups['review'], 'application')} {'needs' if groups['review'] == 1 else 'need'} review."
    elif not requests:
        title = "Where should you start if records are missing?"
    elif status == "action":
        title = "What should you ask IT about these transfers?"
    elif groups["verify"] or status == "unknown":
        title = "What should you ask your provider to verify?"
    else:
        title = "What about the rest of your AWS setup?"
    detail = ("The Advanced Pilot helps you decide which upgrades to test, checks whether supported AWS "
              "website settings allow unencrypted visits, and drafts a message for your IT provider.")
    if not requests or status == "unknown" or (status == "action" and not groups["review"]):
        detail += " Your provider will still need to confirm missing evidence."
    return dict(title=title, detail=detail)


def _delivery(apps, unmatched):
    """Build display text only after masking. Do not imply a lost file or a successful retry."""
    def line(name, n):
        return f"{name} · {count(n, 'failed attempt')} to finish an upload"
    rows = [line(a["name"], a["failed_completions"]) for a in apps if a["failed_completions"]]
    if unmatched:
        rows.append(line("Sender unconfirmed", unmatched))
    return dict(items=rows, action="Ask IT to check the retry history and confirm the intended files arrived." if rows else "")


def summarize(facts, lifetime="unknown", redact=False):
    """Return the single source of truth for the CLI, local HTML and JSON."""
    scan = clean(deepcopy(facts))
    _validate(scan)
    if redact:
        _mask(scan)
    apps = scan["applications"]
    for app in apps:
        app["state"] = classify(app["counts"])
        app["action"] = _app_advice(app)
    # A caller-supplied priority breaks ties only. Names never establish data sensitivity.
    apps.sort(key=lambda a: (a["state"] not in ("traditional", "mixed"),
                             a.get("priority") != "high", list(STATES).index(a["state"]),
                             a["name"].casefold(), a["region"]))
    app_counts = Counter(a["state"] for a in apps)
    groups = dict(review=app_counts["mixed"] + app_counts["traditional"],
                  verify=app_counts["unseen"] + app_counts["unclear"], observed=app_counts["hybrid"])
    c = scan["counts"]
    n = sum(c.values())
    open_logs = sum(b["logging"]["state"] != "enabled" for b in scan["buckets"])
    unknown_senders = sum(r["requests"] for r in scan["unmatched"])
    missing = sum(not any(b["counts"].values()) for b in scan["buckets"])
    incomplete = bool(not n or open_logs or missing or scan["issues"] or scan["inventory_limited"] or
                      scan["log_sample"]["limit_reached"] or scan["failed_completions"] or
                      groups["verify"] or unknown_senders or c["unknown"])
    if c["classical"]:
        status, heading = "action", "Review the protection used"
        lead = (f"{c['classical']:,} of {count(n, 'sampled request')} used standard encryption "
                "without the added protection against future quantum computers.")
        if groups["review"]:
            first = apps[0]
            focus = first["name"]
            if first["state"] == "mixed":
                heading = "Protection varied across requests"
            fc = first["counts"]
            action = (f"{fc['classical']} of {count(sum(fc.values()), 'request')} linked to this entry "
                      "used the standard method alone. " + first["action"])
        else:
            focus = next(r["bucket"] for r in scan["unmatched"] if r["method"] == "classical")
            action = ("Identify the job from the time and destination of the standard-only request. "
                      "Check its software and connection settings before choosing an update.")
        why = ("Someone could save encrypted traffic today and try to read it with a future quantum computer. "
               "Changing the software later cannot change a copy already collected.")
    elif not n:
        status, heading = "unknown", "We couldn’t verify a transfer"
        lead = "No matching S3 requests were available. How your files traveled is still unknown."
        if not scan["buckets"]:
            focus = "Confirm the account and storage location"
            action = ("Ask IT which account and region hold the backup. Check that your sign-in can list "
                      "those locations. If your provider runs it elsewhere, ask for a recent transfer record.")
        elif open_logs:
            focus = "Check transfer logging"
            action = ("Pick one important backup. Ask whether S3 file activity was logged for that location "
                      "and date. Check costs before enabling logging, then retest with dummy data.")
        else:
            focus = "Find one recent backup"
            action = ("Match the last backup time and destination to the original records. Check log delivery "
                      "and read permissions. For a recent run, try --days 1.")
        why = "A missing record can mean the job was outside this sample. It does not prove a backup failed."
    elif c["unknown"]:
        status, heading = "unknown", "Some connections need evidence"
        lead = f"We could not tell how {count(c['unknown'], 'request')} established encryption."
        focus = next((a["name"] for a in apps if a["state"] == "unclear"), "Check the original records")
        action = ("Match a recent file transfer to its original AWS record. Ask IT to verify the connection "
                  "details before recommending any upgrade.")
        why = "An incomplete record cannot tell you whether the connection used post-quantum protection."
    else:
        status = "partial" if incomplete else "observed"
        heading = "Extra protection seen in the sample"
        lead = (f"{count(n, 'sampled request')} used post-quantum protection on the connection to S3. "
                "This cannot confirm every backup.")
        focus = "Check what the sample missed" if incomplete else "Confirm the right backup"
        action = ("Match the date and destination of a sensitive backup to the records. Check missing "
                  "applications and logging before relying on the result." if incomplete else
                  "Compare these records with your own backup schedule. Repeat after a software change.")
        why = "One large file can create many requests. A high request count can hide an entirely missing backup."
    if n and c["hybrid"] and c["hybrid"] != n:
        lead += f" {count(c['hybrid'], 'request')} used the added protection."
    if c["classical"] and c["unknown"]:
        lead += f" The method was unclear for {count(c['unknown'], 'request')}."
    scan.update(edition="Community", version=__version__, masked=redact, status=status,
                heading=heading, lead=lead, focus=focus, action=action, why=why,
                delivery=_delivery(apps, scan["unmatched_failures"]),
                pilot_invitation=_pilot_invitation(groups, n, status),
                lifetime=lifetime, lifetime_tip=LIFETIMES[lifetime][1],
                application_counts=groups, unmatched_requests=unknown_senders,
                logging_needs_review=open_logs, buckets_without_requests=missing,
                coverage_limited=incomplete, pilot_url=PILOT)
    return scan


def terminal(data):
    kind = "FICTIONAL DEMO · No AWS account contacted" if data["demo"] else data["account"]
    apps, g, s = data["applications"], data["application_counts"], data["log_sample"]
    flags = {"action": "ACTION NEEDED", "unknown": "NEEDS EVIDENCE", "partial": "PARTIAL VIEW",
             "observed": "OBSERVED IN SAMPLE"}
    lines = [f"QuantumCheck Community {__version__}  |  {kind}", "",
             f"{flags[data['status']]}  ·  {data['heading']}", data["lead"], "",
             f"Start here  ·  {data['focus']}", data["action"], data["lifetime_tip"], "",
             f"{count(len(apps), 'application entry', 'application entries')}  ·  "
             f"{g['review']} to review  ·  {g['verify']} unverified",
             f"{count(g['observed'], 'application')} used extra protection on every sampled request."]
    for app in apps:
        lines.append(f"  {STATES[app['state']]:<23} {app['name']}  ·  {app['region'] or app['type']}")
    if data["unmatched_requests"]:
        lines.append(f"  Sender unconfirmed for {count(data['unmatched_requests'], 'request')}. See the transfer details.")
    delivery = data["delivery"]
    if delivery["items"]:
        lines.extend(["", "Check delivery", *("  " + item for item in delivery["items"]), delivery["action"]])
    lines.extend(["", "Upload requests     " + describe(data["upload_counts"]),
                  "Download requests   " + describe(data["download_counts"]),
                  f"Sample  ·  {count(s['days'], 'day')}  ·  {s['files']} of {s['files_listed']} listed log files read"
                  + ("  ·  Sampling limit reached" if s["limit_reached"] else "")])
    if data["logging_needs_review"] or data["issues"] or data["inventory_limited"] or data["buckets_without_requests"]:
        lines.append(f"Coverage  ·  Logging checks needed {data['logging_needs_review']}  ·  "
                     f"Locations without matching requests {data['buckets_without_requests']}  ·  "
                     f"Notices {len(data['issues'])}")
        if data["inventory_limited"]:
            lines.append("Application discovery was incomplete. Confirm the workload list with IT.")
    invite = data["pilot_invitation"]
    lines.extend(["One AWS account. A file can generate many requests. This check does not detect break-ins.",
                  "", invite["title"], invite["detail"], "Join the Advanced Pilot (optional)  ·  " + PILOT])
    return "\n".join(lines)
