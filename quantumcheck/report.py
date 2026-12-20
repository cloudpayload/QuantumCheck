"""Turn a review result into a short report for an organization or research team.

This report includes run labels and dates. Share it only with authorized readers.

The wording here never upgrades a result. A HOLD is reported as open, level 1
never claims coverage, and evidence that was not evaluated is listed as such.
"""
import html
from datetime import date

from . import __version__
from .engine import LEVELS, REASONS, START, PART, END, PUT, kind, review, time_utc

# Plain wording for every reason the engine can report: (what we found, what happens next).
PLAIN = {
    "unresolved destination": (
        "An S3 write has incomplete or conflicting event details.",
        "Check the original request parameters and object resource in the trail."),
    "object timestamp conflict": (
        "The object time differs from the upload or start event by more than five minutes.",
        "Verify the object version, upload duration and event times."),
    "object version conflict": (
        "S3 and the log identify different versions of this object.",
        "Collect the version written by the scheduled job."),
    "part list conflict": (
        "The part numbers or counts disagree across the available sources.",
        "Review the complete S3 part list and the completion request."),
    "invalid completion evidence": (
        "A logged completion list cannot be interpreted reliably.",
        "Check the complete original event and the S3 part list."),
    "direct path unconfirmed": (
        "We have not confirmed that uploads go straight to Amazon S3 without a proxy that ends "
        "the encrypted connection.", "Confirm the network path from the upload host."),
    "scope changed or unknown": (
        "The scope of this review was changed or has not been confirmed.",
        "Confirm the scope against the last agreed version."),
    "custody unconfirmed": (
        "We have not confirmed that the schedule, the cloud log and the object facts are held "
        "by separate parties.", "Confirm who holds each source and who is able to edit it."),
    "delivery window open": (
        "Cloud log delivery for this period may not be finished.",
        "Repeat the review after the agreed waiting period."),
    "export scope unconfirmed": (
        "We have not confirmed that the cloud log export contains every relevant event.",
        "Review the trail's event selectors and how the export was produced."),
    "no upload events observed": (
        "The cloud log export contains no upload requests.",
        "Check the export period, the trail's event selectors and the destination."),
    "classical observed": (
        "At least one recorded upload request used a classical key exchange.",
        "Identify the client that sent it, then update or reconfigure that client."),
    "unknown observed": (
        "At least one recorded upload request carries no usable key exchange information.",
        "Find out which client or service sent it."),
    "missing event ID": (
        "A log record has no event ID.", "Retrieve the original log files."),
    "conflicting event ID": (
        "Two different log records share one event ID.",
        "Retrieve the original log files and validate them."),
    "no schedule": (
        "No schedule was supplied, so coverage cannot be assessed.",
        "Supply the agreed schedule."),
    "event outside the schedule": (
        "The cloud log shows a write that matches no scheduled upload.",
        "Find out what wrote to this destination outside the schedule."),
    "unscheduled object": (
        "Object facts were supplied for an upload that is not in the schedule.",
        "Check the schedule against the object list."),
    "object facts missing": (
        "Amazon S3 object facts are missing for this upload. The object may not exist.",
        "Check whether the object exists and collect its attributes."),
    "object modified outside the window": (
        "Amazon S3 reports that this object was last written outside the scheduled window.",
        "Find out whether the object was replaced after the scheduled run."),
    "unexpected operation": (
        "The cloud log shows another kind of write to this destination during the window.",
        "Review that request."),
    "failed or inconsistent event": (
        "A recorded upload request failed or is inconsistent.",
        "Review the failed attempt and what followed it."),
    "unsupported caller": (
        "A request came from an AWS service or an identity type this review does not support, "
        "so the log carries no key exchange for it.", "Review that path separately."),
    "unexpected principal": (
        "A request came from an identity other than the agreed uploader.",
        "Find out who or what made the request."),
    "account or region mismatch": (
        "A request was recorded in a different account or Region than agreed.",
        "Check the destination and the trail."),
    "classical exchange": (
        "This request used a classical key exchange.",
        "Update or reconfigure the client that sent it."),
    "unknown exchange": (
        "This request carries no usable key exchange information.",
        "Find out which client or service sent it."),
    "invalid event ID": (
        "The log record for this request has a missing or conflicting event ID.",
        "Retrieve the original log files and validate them."),
    "ambiguous events": (
        "One request appears in more than one log record.",
        "Retrieve and compare the original log files."),
    "upload event missing": (
        "No log record was found for this upload.",
        "Compare the job history, object version and original trail for this date."),
    "upload repeated": (
        "This object was uploaded more than once during the window.",
        "Find out why the upload ran again."),
    "unexpected multipart operation": (
        "The log shows multipart requests for an object that Amazon S3 holds as a single part.",
        "Find out whether an earlier multipart attempt was abandoned."),
    "start event missing": (
        "The log record for the start of this upload is missing.",
        "Retrieve the missing log record."),
    "start event repeated": (
        "This upload was started more than once.",
        "Find out whether an earlier attempt was abandoned."),
    "completion event missing": (
        "The log record for the completion of this upload is missing.",
        "Retrieve the missing log record."),
    "completion event repeated": (
        "This upload was completed more than once.", "Review both completion requests."),
    "unexpected PutObject": (
        "The log shows a single-request upload for an object that Amazon S3 holds in parts.",
        "Find out which upload produced the stored object."),
    "upload ID missing or not unique": (
        "The part uploads do not all belong to one upload session.",
        "Find out whether an earlier attempt was abandoned."),
    "part number not logged": (
        "A part upload was recorded without a usable part number.",
        "Retrieve the original log record."),
    "part repeated": (
        "This part was uploaded more than once.", "Find out why, and review each attempt."),
    "part event missing": (
        "A part upload has no log record in the supplied evidence.",
        "Retrieve the missing log record if available. Check the S3 part list."),
    "more parts than the object holds": (
        "The cloud log shows more part numbers than Amazon S3 reports for the object.",
        "Find out which parts were replaced or left out at completion."),
    "inconsistent operation times": (
        "The recorded times of this upload's requests are out of order.",
        "Review the log records for this upload."),
    "level 3 requires client receipts": (
        "Level 3 was requested, but no uploader receipts were supplied.",
        "Supply receipts, or request a level 2 review."),
    "unscheduled receipt": (
        "A receipt was supplied for an upload that is not in the schedule.",
        "Check the schedule against the receipts."),
    "invalid operation": (
        "A receipt names an operation this review does not support.", "Review that receipt."),
    "unexpected part": (
        "A receipt carries a part number where none belongs.", "Review that receipt."),
    "ambiguous upload ID": (
        "The receipts for this upload do not share one upload session, or share it with "
        "another upload.", "Review the receipts for this upload."),
    "completion list unavailable": (
        "The uploader's completion list is missing or unusable.",
        "Obtain the list of parts the uploader sent for completion."),
    "completion list differs from the object's part count": (
        "The uploader's completion list does not match the part count Amazon S3 reports.",
        "Find out which request completed the stored object."),
    "unplanned operation": (
        "A receipt records a request this upload should not have needed.",
        "Review that receipt."),
    "ambiguous receipts": (
        "More than one receipt exists for this request.", "Find out why it was sent again."),
    "missing receipt": (
        "The uploader has no receipt for this request.",
        "Obtain the receipt, or find out which client sent the request."),
    "receipt target mismatch": (
        "A receipt names a different destination than the schedule.", "Review that receipt."),
    "retry history requires review": (
        "The uploader retried this request at least once.",
        "Review every attempt, including the ones that failed."),
    "part absent or ETag mismatch": (
        "This part's receipt does not match the uploader's completion list.",
        "Find out which request produced the completed part."),
    "ambiguous or missing request ID": (
        "This receipt has no request ID, or shares one with another receipt.",
        "Review the uploader's records."),
    "missing event": (
        "The uploader has a receipt for this request, but the cloud log has no record of it.",
        "Retrieve the missing log record."),
    "wrong API operation": (
        "The log record for this request shows a different operation than the receipt.",
        "Review the receipt and the log record."),
    "upload ID conflict": (
        "The receipt and the log record name different upload sessions.",
        "Review the receipt and the log record."),
    "part number conflict": (
        "The receipt and the log record name different part numbers.",
        "Review the receipt and the log record."),
    "invalid response fields": (
        "The log record for this request is malformed.", "Retrieve the original log record."),
    "request ID conflict": (
        "The receipt and the log record carry different request IDs.",
        "Review the receipt and the log record."),
    "missing event request ID": (
        "A log record for this upload has no request ID.", "Retrieve the original log record."),
    "unattributed event": (
        "The cloud log shows a request for this upload that no receipt accounts for.",
        "Find out which client sent it."),
}

HEADLINE = {
    1: "Every recorded upload request used hybrid post-quantum key exchange.",
    2: "Scheduled uploads matched the log and S3 object checks.",
    3: "The scheduled uploads also matched the client receipts.",
}
MEANING = {
    1: "Key exchange on recorded requests. No statement about uploads missing from the log.",
    2: "Schedule, recorded operations and S3 object facts agree.",
    3: "Each logged request also matches a client receipt.",
}
STEP_NAMES = {START: "Start request", END: "Completion request", PUT: "Upload request"}


def plain(reason):
    return PLAIN.get(reason, (f"Evidence needs review: {reason}.", "Check the review details."))


def _where(step):
    if step["operation"] == PART:
        return "Part upload" if step["part"] is None else f"Part {step['part']}"
    return STEP_NAMES.get(step["operation"], "Request")


def _blocks(bundle, result, customer, provider, prepared, sample):
    """Return the report as a list of (kind, content) blocks."""
    level, held = result["level"], result["decision"] == "HOLD"
    plan = bundle["plan"]
    blocks = [("h1", "Hybrid TLS evidence review")]
    if sample or bundle.get("synthetic") is True:
        blocks.append(("note", "SAMPLE. Generated from fictional data. For demonstration only."))
    period = "not stated"
    if level == 1:
        try:
            times = [time_utc(e.get("eventTime")) for e in bundle["logs"] if kind(e) == "upload"]
            if times:
                period = f"{min(times):%Y-%m-%dT%H:%M:%SZ} to {max(times):%Y-%m-%dT%H:%M:%SZ}"
        except ValueError:
            period = "unavailable in the supplied events"
    elif plan:
        period = f"{min(j['start'] for j in plan)} to {max(j['end'] for j in plan)}"
    blocks.append(("table", ("", ""), [
        ("Prepared for", customer), ("Prepared by", provider), ("Date", prepared),
        ("Subject", "Recorded S3 requests" if level == 1 else "Scheduled uploads to Amazon S3"), ("Review period (UTC)", period),
        ("Level of review", f"{level} of 3, {LEVELS[level]}")]))

    blocks.append(("p", "This review checks whether the TLS connection to Amazon S3 used both "
                        "classical and post-quantum key exchange."))

    # Findings use the run labels in the supplied schedule.
    attached, findings = set(), []
    for job in result["jobs"]:
        if job["linked"]:
            continue
        entry = plan[job["position"] - 1]
        label = f"{entry['run']} ({entry['start'][:10]})"
        stepped = set()
        for step in job["review_steps"]:
            for reason in step["reasons"]:
                findings.append((label, _where(step)) + plain(reason))
                stepped.add(reason)
        for reason in job["reasons"]:
            if reason not in stepped:
                findings.append((label, "Whole upload") + plain(reason))
        attached.update(job["reasons"])
    general = [plain(r) for r in result["reasons"] if r not in attached]
    count = len(findings) + len(general)

    blocks.append(("h2", "Result"))
    if level >= 2 and result["planned"]:
        runs = "upload" if result["planned"] == 1 else "uploads"
        requests = "request" if result["observed"] == 1 else "requests"
        blocks.append(("p", f"{result['linked']} of {result['planned']} scheduled {runs} "
                            "matched the technical checks. "
                            f"{result['hybrid']} of {result['observed']} recorded upload "
                            f"{requests} showed hybrid key exchange."))
    if held:
        blocks.append(("strong", "HOLD. We cannot confirm this yet. "
                                 + ("1 finding needs" if count == 1 else f"{count} findings need")
                                 + " review."))
        blocks.append(("p", "Keep your backups running. Check the findings below before "
                            "reporting coverage. This result cannot establish whether a "
                            "backup succeeded."))
    else:
        blocks.append(("strong", "SUPPORTED. " + HEADLINE[level]))
        blocks.append(("p", result["claim"]))
    blocks.append(("p", result["limits"]))

    if held:
        blocks.append(("h2", "What needs attention"))
        if general:
            blocks.append(("table", ("Finding", "Next step"), general))
        if findings:
            blocks.append(("table", ("Scheduled upload", "Where", "Finding", "Next step"),
                           findings))

    coverage = {"not assessed": "Not assessed at this level",
                "established": "Established for every scheduled upload",
                "not established": "Not established"}[result["coverage"]]
    rows = []
    if level >= 2:
        rows += [("Scheduled uploads in scope", str(result["planned"])),
                 ("Scheduled uploads matching the technical checks",
                  f"{result['linked']} of {result['planned']}")]
        total = sum(j["parts_in_object"] for j in result["jobs"])
        matched = sum(j["parts_matched"] for j in result["jobs"])
        if total:
            rows.append(("Part uploads matched against S3 counts", f"{matched} of {total}"))
    rows += [("Upload requests found in the cloud log", str(result["observed"])),
             ("Using hybrid post-quantum key exchange",
              f"{result['hybrid']} of {result['observed']}"),
             ("Using classical key exchange", str(result["classical"])),
             ("Key exchange unknown", str(result["unknown"])),
             ("Coverage of scheduled uploads at this level", coverage)]
    reads = result["reads"]
    if sum(reads.values()):
        rows.append(("Downloads and other reads recorded",
                     f"{sum(reads.values())} ({reads['classical']} over a classical connection)"))
    blocks += [("h2", "Counts and coverage"), ("table", ("Measure", "Result"), rows)]

    blocks.append(("h2", "Review levels"))
    # One line per level, so an observed result is never mistaken for coverage.
    by_level = []
    for k in LEVELS:
        if k > level:
            by_level.append((f"{k}. {LEVELS[k]}", MEANING[k], "Not requested", ""))
            continue
        r = result if k == level else review(k, bundle["scope"], plan, bundle["objects"],
                                             bundle["logs"], bundle.get("receipts"))
        if k == 1:
            basis = (f"{r['hybrid']} of {r['observed']} recorded upload requests used hybrid "
                     "key exchange.")
        else:
            basis = f"{r['linked']} of {r['planned']} scheduled uploads matched the technical checks."
        by_level.append((f"{k}. {LEVELS[k]}", MEANING[k],
                         "Supported" if r["decision"] == "SUPPORTED" else "Open", basis))
    blocks.append(("table", ("Level", "What it checks", "Result", "Basis"), by_level))

    sources = bundle.get("sources") or {}
    files = sources.get("files")
    log_note = "Used"
    if files is not None:
        log_note = f"Used. {len(files)} log files read, each recorded with its SHA-256 hash"
    unused = set(result["not_evaluated"])

    def status(name, given, needed):
        if name in unused:
            return "Supplied, not evaluated at this level"
        if not given:
            return "Not supplied" if needed else "Not supplied, not needed at this level"
        return "Used"

    blocks += [("h2", "Evidence used"), ("table", ("Source", "Expected custodian", "Status"), [
        ("Cloud log (AWS CloudTrail data events)", "Log owner or independent audit team",
         log_note if bundle["logs"] else "Not supplied"),
        ("Agreed schedule", "Job owner", status("schedule", bool(plan), level >= 2)),
        ("Amazon S3 object facts", "Amazon S3, collected by the reviewer",
         status("object facts", bool(bundle["objects"]), level >= 2)),
        ("Uploader receipts", "Upload operator",
         status("client receipts", "receipts" in bundle, level >= 3))])]
    if result["notes"]:
        notes = {"classical read observed":
                 "A download or other read of a scheduled object used a classical connection. "
                 "Reads are outside the upload claim. Treat this as a separate finding."}
        blocks.append(("ul", [notes.get(n, n) for n in result["notes"]]))

    blocks += [("h2", "What this review does not cover"), ("ul", [
        "Whether a backup completed, is intact, or can be restored.",
        "Connections that end at a proxy before reaching Amazon S3.",
        "Encryption of the files themselves, before upload or in storage.",
        "Activity outside the supplied evidence and review period.",
        "Any requirement to be met under a law, contract or standard. This is an evidence "
        "review, not a certification."])]
    blocks.append(("small", f"Produced with QuantumCheck {__version__}. Keep the evidence and this "
                            "report private."))
    return blocks


def _cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def _markdown(blocks):
    out = []
    for kind, content, *rest in blocks:
        if kind == "h1":
            out.append(f"# {content}")
        elif kind == "h2":
            out.append(f"## {content}")
        elif kind == "strong":
            out.append(f"**{content}**")
        elif kind == "note":
            out.append(f"> **{content}**")
        elif kind == "small":
            out.append(f"*{content}*")
        elif kind == "ul":
            out.append("\n".join(f"- {item}" for item in content))
        elif kind == "table":
            head, rows = content, rest[0]
            lines = ["| " + " | ".join(_cell(h) for h in head) + " |",
                     "|" + "|".join("---" for _ in head) + "|"]
            lines += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows]
            out.append("\n".join(lines))
        else:
            out.append(content)
    return "\n\n".join(out) + "\n"


STYLE = ("body{font:15px/1.45 Arial,sans-serif;color:#152f47;max-width:820px;margin:32px auto;"
         "padding:0 24px}h1{border-top:5px solid #00786a;padding-top:12px;font-size:26px;margin-bottom:8px}h2{font-size:18px;margin-top:28px;"
         "border-bottom:1px solid #c8ced6;padding-bottom:4px}table{border-collapse:collapse;"
         "width:100%;margin:10px 0}td,th{border:1px solid #c8ced6;padding:6px 9px;"
         "text-align:left;vertical-align:top}th{background:#e3f2f0}td{overflow-wrap:anywhere}.result{font-size:17px;"
         "font-weight:bold;color:#006552}.hold{color:#8b3d12}"
         ".note{border:1px solid #9a3412;padding:8px 12px;color:#9a3412;"
         "font-weight:bold}.small{color:#57606a;font-size:13px;margin-top:28px}"
         "@page{size:letter;margin:16mm 15mm;@bottom-left{content:'QuantumCheck    /    S3 upload review';font:10px Arial;color:#57606a}@bottom-right{content:counter(page);font:10px Arial}}h2{break-after:avoid}table,tr{break-inside:avoid}"
         "@media print{body{margin:0;padding:0 1px;max-width:none;font-size:12px}"
         "h1{font-size:22px}h2{font-size:15.5px;margin-top:18px}td,th{padding:4px 8px}"
         "table{margin:7px 0}p{margin:8px 0}}")


def _html(blocks, title):
    esc = html.escape
    banner = ('@page{@top-left{content:"QuantumCheck    /    SAMPLE    /    FICTIONAL DATA";'
              'font:bold 10px Arial;color:#9a3412}}' if any(b[0] == "note" for b in blocks) else "")
    out = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
           f"<title>{esc(title)}</title><style>{STYLE}{banner}</style></head><body>"]
    for kind, content, *rest in blocks:
        if kind in ("h1", "h2"):
            out.append(f"<{kind}>{esc(content)}</{kind}>")
        elif kind == "strong":
            css = "result hold" if content.startswith("HOLD.") else "result"
            out.append(f'<p class="{css}">{esc(content)}</p>')
        elif kind in ("note", "small"):
            out.append(f'<p class="{kind}">{esc(content)}</p>')
        elif kind == "ul":
            out.append("<ul>" + "".join(f"<li>{esc(i)}</li>" for i in content) + "</ul>")
        elif kind == "table":
            head, rows = content, rest[0]
            cells = "".join(f"<th>{esc(str(h))}</th>" for h in head) if any(head) else ""
            body = "".join("<tr>" + "".join(f"<td>{esc(str(c))}</td>" for c in row) + "</tr>"
                           for row in rows)
            out.append("<table>" + (f"<tr>{cells}</tr>" if cells else "") + body + "</table>")
        else:
            out.append(f"<p>{esc(content)}</p>")
    out.append("</body></html>")
    return "\n".join(out) + "\n"


def render(bundle, result, customer, provider, prepared=None, fmt="md", sample=False):
    """Return the review report as Markdown or HTML text."""
    if fmt not in ("md", "html"):
        raise ValueError("Format must be md or html")
    missing = [r for r in result["reasons"] if r not in REASONS]
    if missing:
        raise ValueError("Unknown reason in result")
    prepared = prepared or date.today().isoformat()
    blocks = _blocks(bundle, result, customer, provider, prepared, sample)
    return _markdown(blocks) if fmt == "md" else _html(blocks, "Hybrid TLS evidence review")
