"""Self-contained, print-friendly local report. No telemetry or remote resources."""
from base64 import b64encode
from hashlib import sha256
from html import escape as esc

from .community import LIFETIMES, METHODS, PILOT, STATES, count, describe

CSS = """
:root{--ink:#0b3439;--muted:#476164;--green:#006856;--border:#cfded8;--amber:#854109;--gold:#ffcf83;--pale:#e4f4ee;--paper:#fff}
*{box-sizing:border-box}
body{margin:0;background:#f5f8f6;color:var(--ink);font:16px/1.5 system-ui,-apple-system,sans-serif;overflow-wrap:anywhere}
main,.wrap{width:min(1060px,92%);margin:auto}
header{background:white;border-bottom:1px solid var(--border)}
.wrap,.row,.brand,.bar,.prompt{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px}
.wrap{padding:17px 0}.brand{font-size:23px;font-weight:750;letter-spacing:-1px;gap:9px}
.brand span{color:var(--green)}.brand svg{width:32px;height:32px}
small,.small,.meta{font-size:14px;color:var(--muted)}
.tag,.flag,.kicker{font-size:12px;letter-spacing:1.5px;text-transform:uppercase;font-weight:750;line-height:1.5}
.flag{background:#fff0d6;color:var(--amber);padding:9px;text-align:center}
.tag{letter-spacing:1px;color:var(--green);padding:4px 10px;background:var(--pale);border-radius:6px}
h1,h2,h3,p,ul{margin:0}
h1{font:normal clamp(34px,4.2vw,53px)/1.06 Georgia,serif;letter-spacing:-1.3px;max-width:19ch;margin:12px 0 14px;text-wrap:balance}
h2{font-size:23px;letter-spacing:-.55px;line-height:1.25}h3{font-size:18px;line-height:1.35}
main{padding:32px 0 38px}
.hero{background:#0a343b;color:#fff;border-radius:21px;display:grid;grid-template-columns:1.3fr 1fr;gap:32px;align-items:center;padding:clamp(24px,3.2vw,38px)}
.hero .kicker{color:var(--gold)}.hero .lead{color:#e2f1ed;max-width:56ch;font-size:17px}
.observed .kicker{color:#99f0d4}
.first{padding:23px;border-radius:14px;background:#14494e;border:1px solid #487477}
.first .kicker{color:#a2edcf}.first h2{margin:8px 0}
.first p{color:#eef7f5}.why{padding:18px 4px 23px}.why strong{color:var(--green)}
.section{margin-top:30px}.subtitle{margin-top:5px;color:var(--muted);font-size:15px}
.panel{background:#fff;border:1px solid var(--border);border-radius:14px;overflow:hidden}
.grid{display:grid;grid-template-columns:repeat(3,1fr)}
.metric{display:flex;align-items:center;gap:15px;padding:15px 21px;line-height:1.28}
.metric+.metric{border-left:1px solid var(--border)}
.metric b{font:normal 40px/1 Georgia,serif;font-variant-numeric:lining-nums}
.metric span{font-size:15px;font-weight:600}
.metric:nth-child(1){color:var(--amber)}.metric:nth-child(3){color:var(--green)}
.delivery{margin-top:17px;padding:14px 18px;border-left:4px solid #bf6b14;border-radius:4px 12px 12px 4px;background:#fff1da;break-inside:avoid}
.delivery h3,.delivery-tag{color:var(--amber)}.delivery p{margin-top:4px}
.delivery-tag{display:block;font-weight:650;font-size:14px;margin-top:4px}
.bar{margin-bottom:14px;align-items:end}
summary{cursor:pointer;font-weight:700;padding:17px 20px;color:var(--ink)}
summary:hover{background:#edf6f2}
summary::marker{color:var(--green)}
details+details{border-top:1px solid var(--border)}
summary .line{display:inline-grid;align-items:center;gap:16px;grid-template-columns:minmax(145px,1fr) 180px minmax(180px,1.1fr);width:calc(100% - 26px);vertical-align:middle}
.line small{font-weight:400;line-height:1.45}
.label{justify-self:start;font-size:13px;letter-spacing:.1px;padding:5px 10px;color:#335674;background:#eaf0f6;border-radius:7px}
.mixed,.traditional{color:var(--amber);background:#ffefd5}
.hybrid{background:var(--pale);color:var(--green)}
.inside{padding:0 22px 20px}
.inside p+p,.inside>div+div,.inside>div+p{margin-top:10px}
.meta{margin-top:8px}.route{padding:9px 0 0;border-top:1px solid var(--border);font-size:14px}
.notes{padding:18px 22px;background:#eef4f2;border-radius:12px;margin:14px 0}
.prompt{justify-content:start;gap:14px}
select,button,a.cta{font:inherit;font-size:15px;color:var(--ink);background:white;border:1px solid #759895;border-radius:8px;font-weight:650;padding:9px 13px;cursor:pointer;max-width:100%}
button:hover,select:hover{background:#edfbf5}
:focus-visible{outline:3px solid #d88a2b;outline-offset:3px}
#tip{margin-top:8px;color:var(--muted)}
.transfer{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:14px}
.box{padding:19px 21px}
.strip{display:flex;gap:2px;overflow:hidden;margin:15px 0 10px;height:10px;border-radius:4px;background:#dae6e3}
.strip span{display:block;background:#00846a}.strip .std{background:#d5892f}.strip .un{background:#8ca0b8}
.panel .box+.box{border-top:1px solid var(--border)}
.note{margin-top:16px;padding-left:14px;border-left:3px solid #d18e39}
.note p{margin-top:4px}
.banner{padding:24px 26px;background:#dff1eb;border-radius:16px;display:grid;grid-template-columns:1fr auto;align-items:center;gap:22px}
.banner p{max-width:63ch;margin-top:8px}
a.cta{display:inline-block;background:var(--green);border:1px solid var(--green);color:white;text-decoration:none;padding:13px 18px;text-align:center}
a.cta:hover{background:#06443e}
footer{margin-top:24px;border-top:1px solid var(--border);padding-top:17px}
[hidden]{display:none!important}
@media(max-width:820px){.hero,.banner{grid-template-columns:1fr;gap:18px}.hero h1{max-width:none}
.first{padding:17px}.metric{gap:10px;padding:14px}.metric b{font-size:32px}.metric span{font-size:14px}
summary .line{grid-template-columns:minmax(0,1fr) auto;gap:5px 10px}.line small{grid-column:1/-1}
.banner a{justify-self:start}.transfer{gap:10px}.inside{padding:0 16px 16px}.box,summary{padding:16px}}
@media(max-width:560px){main{padding-top:18px}.hero{padding:20px;border-radius:15px}.hero .lead{font-size:16px}.wrap{padding:13px 0}.brand{font-size:21px}
.flag{font-size:11px;letter-spacing:.8px}.section{margin-top:24px}.metric{display:block;padding:11px}.metric b{display:block;margin-bottom:6px}
.metric span{font-size:13px}.transfer{grid-template-columns:1fr}.notes,.banner{padding:16px}
summary .line{display:inline-flex;align-items:start;flex-direction:column;gap:6px}.bar button{font-size:14px;padding:7px 10px}
h2{font-size:21px}.label{padding:4px 8px}body{font-size:15px}}
@media print{@page{margin:13mm}body{background:white;font-size:10pt}main,.wrap{width:100%}.hero,.first,.hero .kicker,.hero .lead,.first p,.first .kicker{color:var(--ink);background:white}
.hero{padding:0;display:grid;grid-template-columns:1.1fr 1fr}.hero h1{font-size:24pt}.hero .lead{font-size:11pt}
button,.banner,select{display:none!important}.metric,summary,.inside,.box,.notes{padding:8px}
.section{margin-top:13px}details,.hero,.note,.transfer{break-inside:avoid}.panel{overflow:visible}.strip{print-color-adjust:exact}}
"""

SCRIPT = """const retention = document.getElementById('years');
const tip = document.getElementById('tip');
function update() {
  const opt = retention.options[retention.selectedIndex];
  tip.textContent = opt.textContent + ' · ' + opt.dataset.tip;
}
retention.disabled = false;
retention.addEventListener('change', update);
update();
const toggle = document.getElementById('toggle');
const disclosures = [...document.querySelectorAll('details')];
function label() {
  toggle.textContent = disclosures.every(d => d.open) ? 'Close details' : 'Expand all details';
}
toggle.hidden = false;
toggle.addEventListener('click', () => {
  const open = !disclosures.every(d => d.open);
  for (const d of disclosures) d.open = open;
  label();
});
for (const d of disclosures) d.addEventListener('toggle', label);
label();"""

LOG_STATES = {"enabled": "Logging on", "partial": "Partial logging", "disabled": "Logging off",
              "unknown": "Check logging"}
METHOD_LABELS = {"hybrid": "Extra protection", "classical": "Standard only", "unknown": "Unclear"}
BASIS = {"high": "Likely match from AWS records. Confirm the job with its owner.",
         "mapped": "Matched using your map. Confirm the caller was dedicated to this job.",
         "medium": "Possible match only. No requests have been assigned from this hint.",
         "none": "No confirmed transfer in this sample. The workload may not use S3."}


def _routes(rows):
    out = []
    for row in rows:
        last = f' · Latest {esc(row["latest"])}' if row["latest"] else ""
        out.append(f'<div class="route"><b>{esc(row["bucket"])}</b> · {esc(row["direction"])} · '
                   f'{count(row["requests"], "request")} · {METHOD_LABELS[row["method"]]}{last}</div>')
    return "".join(out)


def _app(app):
    state, counts = app["state"], app["counts"]
    sample = describe(counts) if sum(counts.values()) else "No data requests linked to this entry"
    if app["failed_completions"]:
        sample += '<span class="delivery-tag">Check delivery</span>'
    where = " · ".join(esc(str(app[k])) for k in ("type", "region", "owner") if app.get(k))
    return f"""<details><summary><span class="line"><span>{esc(app["name"])}</span>
<span class="label {state}">{STATES[state]}</span><small>{sample}</small></span></summary>
<div class="inside"><p><b>Next step</b> · {esc(app["action"])}</p>
<p class="meta">{where} · {BASIS[app["confidence"]]}</p>{_routes(app["routes"])}</div></details>"""


def _location(row):
    log = row["logging"]
    sample = describe(row["counts"]) if sum(row["counts"].values()) else "No matching requests"
    return f"""<details><summary><span class="line"><span>{esc(row["name"])}</span>
<span class="label">{LOG_STATES[log["state"]]}</span><small>{sample}</small></span></summary>
<div class="inside"><p>{esc(log["reason"])} {esc(log["action"])}</p>
<p class="meta">{esc(row["region"])}</p></div></details>"""


def _transfer(title, counts):
    total = sum(counts.values())
    segments = ""
    if total:
        segments = "".join(f'<span class="{style}" style="flex:{counts[k]}"></span>'
                           for k, style in zip(METHODS, ("extra", "std", "un")) if counts[k])
    text = describe(counts) if total else "No matching requests. Protection remains unknown."
    return f"""<div class="panel box"><h3>{title} · {count(total, 'request')}</h3>
<div class="strip" aria-hidden="true">{segments}</div><div class="small">{text}</div></div>"""


def _delivery(delivery):
    if not delivery["items"]:
        return ""
    lines = "".join(f"<p>{esc(item)}</p>" for item in delivery["items"])
    return (f'<section class="delivery" aria-label="Check delivery"><h3>Check delivery</h3>{lines}'
            f'<p>{esc(delivery["action"])}</p></section>')


def _notice(data):
    notes = []
    if data["unmatched_requests"]:
        text = count(data["unmatched_requests"], "request")
        notes.append(f"""<details><summary>Sender unconfirmed · {text}</summary>
<div class="inside"><p>Match the times and locations below to the job history before changing any software.</p>
{_routes(data["unmatched"])}</div></details>""")
    if data["inventory_limited"]:
        notes.append('<div class="box">Some applications may be missing. Confirm the list with IT.</div>')
    for row in data["issues"]:
        notes.append(f'<details><summary>{esc(row["service"])} · {esc(row["detail"])}</summary>'
                     f'<div class="inside"><p>{esc(row["action"])}</p><p class="meta">{esc(row["region"])}</p></div></details>')
    return "".join(notes)


def render(data):
    sample = data["log_sample"]
    date = esc(data["as_of"]).replace("T", " ").replace("Z", " UTC")
    badge = ("Fictional example · No AWS account contacted" if data["demo"] else
             "Masked report · Check details before sharing" if data["masked"] else
             "Private report · Keep account details internal")
    status = {"action": "Action needed", "unknown": "More evidence needed",
              "observed": "Seen in this sample", "partial": "Partial coverage"}[data["status"]]
    options = "".join(f'<option value="{key}" data-tip="{esc(tip)}"'
                      + (" selected" if key == data["lifetime"] else "") + f'>{esc(name)}</option>'
                      for key, (name, tip) in LIFETIMES.items())
    signature = b64encode(sha256(SCRIPT.encode()).digest()).decode()
    groups = data["application_counts"]
    names = "".join(_app(a) for a in data["applications"])
    if not names:
        names = '<p class="box">No application was identified. Ask IT to confirm the jobs and permissions in scope.</p>'
    locations = "".join(_location(b) for b in data["buckets"])
    if not locations:
        locations = '<p class="box">No storage locations were visible. Verify the account, regions and read permissions.</p>'
    notices = _notice(data)
    limit = "<strong>Sample limit reached.</strong> " if sample["limit_reached"] else ""
    intro = ("A backup can generate many requests. The figures below count those individual requests. "
             "Extra protection means a hybrid post-quantum connection to Amazon S3. "
             "Standard only means the connection used a traditional method to establish encryption.")
    scope = {"selected": "Selected regions", "enabled": "Enabled regions", "fallback": "Fallback region"}
    invite = data["pilot_invitation"]
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{signature}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>QuantumCheck Community | {badge}</title><style>{CSS}</style></head><body>
<header><div class="wrap"><div class="brand">
<svg viewBox="0 0 38 38" fill="none" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M32 17A14 14 0 1 1 21 4M27 27l8 8" stroke="#0a343b"/><path d="m12 17 6 6L34 6" stroke="#008363"/></svg>
<div>Quantum<span>Check</span></div><span class="tag">Community {esc(data['version'])}</span></div>
<div class="small">{esc(data["account"])} · {date}</div></div></header>
<div class="flag">{badge}</div>
<main><section class="hero {data['status']}"><div><div class="kicker">AWS transfer review · {status}</div>
<h1>{esc(data["heading"])}</h1><p class="lead">{esc(data["lead"])}</p></div>
<div class="first"><div class="kicker">Start here</div><h2>{esc(data["focus"])}</h2><p>{esc(data["action"])}</p></div></section>
<p class="why"><strong>Why it matters</strong> · {esc(data["why"])}</p>
<div class="panel grid" aria-label="Application results">
<div class="metric"><b>{groups["review"]}</b><span>Apps to review</span></div>
<div class="metric"><b>{groups["verify"]}</b><span>Unverified apps</span></div>
<div class="metric"><b>{groups["observed"]}</b><span>Apps with extra protection on every sampled request</span></div></div>
{_delivery(data["delivery"])}
<section class="section"><div class="bar"><div><h2>Applications · {len(data["applications"])}</h2>
<p class="subtitle">Open any entry for the evidence and the next step.</p></div>
<button id="toggle" hidden type="button">Expand all details</button></div>
<div class="panel">{names}</div>
<p class="meta">Entries may include cloud functions, servers and jobs you named. One server can run several jobs.
Requests without a reliable match are listed separately. No break-in check was performed.</p></section>
<section class="section banner"><div><h2>{esc(invite["title"])}</h2><p>{esc(invite["detail"])}</p>
<p class="small">Optional · Free with an email code. No report data is sent when you open the link.</p></div>
<a href="{PILOT}" rel="noopener noreferrer" class="cta">Join the Advanced Pilot ↗</a></section>
<section class="section notes">
<div class="prompt"><label for="years"><b>How long must these files stay private?</b></label>
<select disabled id="years">{options}</select></div>
<p id="tip" aria-live="polite">{esc(data["lifetime_tip"])}</p>
<p class="meta">Your selection changes this suggestion only. It stays in the browser.</p></section>
<section class="section"><h2>What AWS recorded</h2><p class="subtitle">{intro}</p>
<div class="transfer">{_transfer("Uploads", data["upload_counts"])}{_transfer("Downloads", data["download_counts"])}</div>
<div class="note"><b>{limit}Read {sample["files"]} of {sample["files_listed"]} listed log files over a {sample["days"]}-day window.</b>
<p>Delivery days represented · {sample["days_sampled"]}. File limit · {sample["file_limit"]}. Missing or delayed records can change these results.</p>
<p class="meta">{scope[data["region_scope"]]} · {esc(", ".join(data["regions"]))}</p></div></section>
<section class="section"><div class="bar"><div><h2>Storage and logging</h2>
<p class="subtitle">Logging checks needed · {data["logging_needs_review"]}. Locations without matching requests · {data["buckets_without_requests"]}.</p></div></div>
<div class="panel">{locations}</div></section>
{('<section class="section"><h2>Coverage notes</h2><div class="panel" style="margin-top:14px">' + notices + '</div></section>') if notices else ''}
<footer class="small"><p>One AWS account · Selected S3 connections only. This review does not certify your business, check stored files or prove every backup ran. Use the separate schedule review to compare expected uploads with evidence.</p></footer>
</main><script>{SCRIPT}</script></body></html>"""
