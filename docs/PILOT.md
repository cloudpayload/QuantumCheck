# Check one scheduled upload at a small or midsize business

Start with a job your IT team understands, such as a nightly export of design files or invoices to Amazon S3. Pick a review period and ask how many uploads were due, how many have matching evidence, and which dates need follow-up.

## For business owners

[Open the fictional report](../samples/scheduled_uploads.pdf). It shows ten planned uploads and eight matches. Ask your IT team to check December 18 and 19 in the original logs and the job history. Keep the schedule intact while they investigate. A missing record by itself cannot establish whether a backup failed.

[See the live AWS pilot (PDF)](../samples/AWS_Pilot.pdf) for a different question. The larger file had 32 parts. Removing one log entry from a copy left every recorded request looking protected. Comparing the log with the file in S3 exposed the gap.

If your team sees this, keep the job running. Ask IT to check the original delivery window, log filters and job history. Record what remains unknown before approving the transfer review.

## For IT teams

Start with the example below. It works offline. AWS permissions are needed only when you gather evidence from your own account.

### Rehearse the review

Run from the repository root with Python 3.10 or later. Use a fresh checkout or an empty `work` folder so previous examples stay intact.

```sh
mkdir -p work
python3 -m quantumcheck example C03 > work/ten-nights.json
python3 -m quantumcheck report work/ten-nights.json --level 2 \
  --organization "Example Manufacturing Co." --reviewer "Internal IT" \
  --format html > work/ten-nights.html
```

Open `work/ten-nights.html` in your browser. The result is **HOLD**. Find `job-9` and `job-10` under **What needs attention**. These are the dates to investigate. Compare [the same log against an eight-night schedule](RESEARCH.md).

## Choose the evidence you can actually obtain

| What your team has | What to do | How to use the answer |
|---|---|---|
| An export of S3 CloudTrail data events | Start at level 1 | Count recorded hybrid, classical and unknown requests. Leave scheduled coverage open. |
| A dated schedule, the log export and attributes for each S3 object | Request level 2 | Investigate missing runs, repeated writes, mismatched parts and any unconfirmed review conditions. |
| The above plus request IDs, retry counts and multipart completion details captured by the upload client | Request level 3 | Compare individual receipts to the log. A test client's receipts only describe that client. |

Choose one predictable object key per run in a general purpose bucket. For software that writes many objects under unpredictable names, stay with level 1. This version compares identifiers literally. Use a simple key and one AWS account for a first trial.

## Prepare a real review

1. Use the [sandbox walkthrough](AWS_VALIDATION.md) with fictional data first. Record unexpected results. Check [estimated charges](COSTS.md) before enabling any new logging.
2. Save the schedule before the upload. Include the expected key, account, Region, uploader and UTC window. Keep a dated copy outside the uploader's control.
3. Confirm the trail selected the intended S3 object data events throughout the window. Allow for delivery, preserve the original files and [validate the delivered logs](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html). Validation cannot prove the selectors included every request.
4. Save the complete `GetObjectAttributes` response for each run. Record the queried bucket, key, time and version separately. Preserve any client receipts, including evidence of retries.
5. Record the five [review conditions](METHOD.md). If one person can rewrite all the evidence, leave `separate_custody` false. The technical findings still show which runs matched. The overall review stays on HOLD.
6. Use the [local review commands](../README.md#review-local-evidence) and keep the resulting bundle and report private. The original `--customer` and `--provider` flags still work as aliases for `--organization` and `--reviewer`.

## Act on the findings

| Finding | First action |
|---|---|
| Scheduled upload has no matching event | Check the scheduler history, the object version and the trail's time range and selectors. |
| A request used classical key exchange | Identify which upload client made the request. Check its configuration and retest in a sandbox. |
| Key exchange is unknown | Check whether the original event contains TLS details and which service made the call. |
| Every run matched but custody remains unconfirmed | Document who can edit each source. Keep the overall finding open. |
| Evidence is supported | Record the review period, level and evidence sources. Continue separate backup and restore tests. |

Keep the original evidence, record the next action and assign an owner. Recheck the same scope after resolving the gap. If your team wants to contribute, share only [approved counts and observations](../.github/ISSUE_TEMPLATE/field-report.md).

## The bundle

| Key | Content |
|---|---|
| `scope` | The five confirmations: `direct`, `same_scope`, `separate_custody`, `settled`, `export_reviewed`. Each is `true` or `false`. Anything but `true` holds levels 2 and 3 |
| `plan` | One entry per run: `run`, `bucket`, `key`, `account`, `region`, `principal`, and `start` and `end` in UTC ending in Z. `account` is the ID CloudTrail records as `recipientAccountId`. `principal` is an IAM user ARN, a role ARN or an exact session ARN |
| `objects` | One entry per run that produced an object: `run`, `parts` and `modified`, with `part_numbers` and `version` when available. `collect` builds these from saved `get-object-attributes` answers |
| `logs` | The CloudTrail event objects for the scheduled destinations. `collect` builds this from delivered log files |
| `receipts` | Optional. One per successful request, from `quantumcheck.receipts.from_response`. Needed for level 3 |
| `sources` | Written by `collect`: file names, SHA-256 hashes and counts |
| `synthetic` | Set for bundled examples. Keep the flag on copies made for exercises so reports remain labeled as samples. |
