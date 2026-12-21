# AWS validation record

[One-page pilot report (PDF)](../samples/AWS_Pilot.pdf) · [Offline replay](../examples/pilot_replay.py) · [Independent test guide](AWS_VALIDATION.md)

## December 20, 2026 · Amazon S3 · us-east-1

**Both scheduled uploads matched. All 35 recorded requests used hybrid TLS on the connection to S3.** The original records showed no missing parts. In a controlled copy, removing one part record left the observed hybrid rate at 100%. Comparing the remaining records with S3's part count exposed the gap.

### Live observations

Project maintainer Saurabh Srivastava ran the test in an isolated AWS sandbox using generated files. A private wrapper ran [QuantumCheck 0.4.1](https://github.com/cloudpayload/QuantumCheck/tree/d5b47155c07bd1f80c979996607033bbe30da572), AWS CLI 2.44.0 and Python 3.13.18. The wrapper recorded the plan before uploading, collected CloudTrail write events and read back S3 object attributes. This report excludes the separate logging probe.

| Scheduled file | Operations in CloudTrail | Hybrid requests | S3 evidence |
|---|---|---:|---|
| 1 MiB | 1 `PutObject` | 1/1 | Expected size |
| 256 MiB | 1 `CreateMultipartUpload`, 32 `UploadPart`, 1 `CompleteMultipartUpload` | 34/34 | Expected size and 32 parts |
| Total | 2 jobs linked out of 2 planned | 35/35 | 2 objects |

Every recorded upload request reported `tlsDetails.keyExchange` = `X25519MLKEM768`. No request reported classical or unknown key exchange. Several requests can share a connection. The counts describe requests.

| Check | Result | Interpretation |
|---|---|---|
| Level 1 · Observed encryption | SUPPORTED | All 35 observed upload requests used hybrid key exchange. |
| Level 2 · Corroborated coverage | HOLD | Both jobs matched. The reviewer left five confirmations open. |
| Level 3 · Request-level verification | Untested | The pilot collected no client receipts. |
| Delivered-log integrity | VERIFIED | AWS CLI validation passed for 6/6 log files and 4/4 digest files. Each exported compressed log matched a fresh download byte for byte. |

The five open items were the direct network path, consistent scope across sources, independent custody, whether delivery had finished and the review of the export. The same reviewer controlled all three sources, so independent custody could not be established. A verified digest checks the integrity of delivered logs. It cannot establish that every request was logged.

The uploads finished at 23:26:56 UTC on December 20. The verified digest window ran from 23:15:33 UTC on December 20 to 02:16:25 UTC on December 21. The initial digest ended before the uploads. Only the later verification covered the upload logs. The object checks compared size and part metadata, without comparing file contents. Exact delivery latency and average bytes per event were not measured.

### Controlled changes to copies

These checks used separate in-memory copies. Neither change occurred on the AWS connection or altered the original CloudTrail files.

| Change | What QuantumCheck detected | Why it matters |
|---|---|---|
| Remove one `UploadPart` event | A missing part event. 34/34 remaining requests were hybrid, but only 31 part records remained for 32 stored parts. | A percentage based only on the available log can stay at 100% after evidence disappears. |
| Substitute one classical exchange | One classical observation | A recorded request using a different exchange is distinguishable from an absent record. |

If a real review shows the first pattern, preserve the schedule and compare the original logs, export filters, delivery window and job history. A missing record alone cannot establish a failed upload or identify how the missing request was protected.

### What the pilot tested

| [Method assumption](METHOD.md#assumptions-about-aws-behavior) | Evidence in this run |
|---|---|
| A1 · Multipart part numbers and upload IDs | The multipart job passed the checks for distinct part numbers and a consistent upload ID through completion. |
| A2 · Object part count and ETag | S3 reported 32 parts. The collector found no conflicting ETag count. The summary does not independently establish the exact ETag format. |
| A3 · Object timing | Both modification times passed the schedule checks. The precise timestamp semantics were not isolated. |
| A4 · Client and CloudTrail request IDs | Untested. No client receipts. |
| A5 · Key exchange field | Present on 35/35 recorded upload requests in this setup. |
| A6 · Operation ordering | No ordering conflict at the five-second tolerance. Clock skew was not deliberately varied. |
| A7 · Part count as a lower bound | 32 distinct part events for 32 stored parts. The edited copy exposed a shortfall. Unlogged retries cannot be ruled out. |

### Reproduce the comparison offline

From the repository root, run `python3 -m examples.pilot_replay`. The [research guide](RESEARCH.md#reproduce-the-two-upload-comparison) lists the expected results. The replay generates fresh fictional inputs, separate from the private AWS evidence. It does not repeat the live negotiation or validate real digests.

This single maintainer-run exercise establishes interoperability for the tested configuration. It cannot establish independent adoption, accuracy across businesses, recovery, protection on earlier network hops or organization-wide readiness. The original evidence and infrastructure identifiers remain private.

## Record another run

Add one entry per run of [AWS_VALIDATION.md](AWS_VALIDATION.md). Record counts and field names only. Leave out account IDs, bucket names, object keys, principals and request IDs. Record failures and surprises as carefully as successes.

## Entry template

| Field | Value |
|---|---|
| Date (UTC) and AWS Region | |
| Run by, and any connection to the maintainer | |
| QuantumCheck version | |
| Upload client and version | |
| Object size, and part count reported by S3 | |
| Operations found and their counts | |
| Key exchange values found | |
| Minutes from upload to log delivery | |
| Stored bytes per log record | |

| Assumption in METHOD.md | Confirmed, contradicted or not tested | Note |
|---|---|---|
| A1 `partNumber` and `uploadId` are logged | | |
| A2 S3 returns the part count, and the ETag agrees | | |
| A3 `LastModified` falls inside the window | | |
| A4 The client's request ID equals the log's | | |
| A5 `tlsDetails.keyExchange` is present | | |
| A6 Event times are in order within five seconds | | |
| A7 Distinct successful part writes meet the stored count | | |

| Bundle | Level 1 | Level 2 | Level 3 | Reasons |
|---|---|---|---|---|
| Untouched evidence, custody as it really was | | | | |
| Control: one part record removed | | | | |
| Control: synthetic classical observation | | | | |

Anything unexpected:
