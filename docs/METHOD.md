# Method

This document states what QuantumCheck claims, what evidence each claim needs, and where the method can be wrong. The code in `quantumcheck/engine.py` is the reference. If this text and the code disagree, the code and its tests decide and this text needs a fix.

## The question

An organization asks whether its scheduled uploads to Amazon S3 used hybrid post-quantum key exchange. Hybrid key exchange combines a traditional method with a post-quantum one. It matters for long-lived secrets because [someone could record encrypted traffic today and try to decrypt it years later](https://www.nist.gov/cybersecurity-and-privacy/what-post-quantum-cryptography).

[Amazon S3 records the key exchange of each request in CloudTrail](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingEncryptionInTransit.PQ-TLS.html), in `tlsDetails.keyExchange`. A count of those records answers a question about the requests that were logged. It cannot answer a question about the uploads that were due, because missing records can change both the denominator and the apparent success rate.

## Sources and who holds them

| Source | Held by | Used from | What it contributes |
|---|---|---|---|
| Cloud log | The organization or a separate audit team, through a CloudTrail trail they control | Level 1 | Which requests reached S3 and the key exchange of each |
| Schedule | Job owner | Level 2 | Which uploads were due, where, by whom and when. Fixed before the logs are read |
| Object facts | Amazon S3, collected by the reviewer with `GetObjectAttributes` | Level 2 | How many parts the finished object has and when it was last written |
| Receipts | Upload operator | Level 3 | The request ID, retry count and completion list the client itself saw |

The value of comparing sources depends on their being held separately. The reviewer states this in the bundle. The tool cannot check it.

## Collection boundaries

In scheduled mode, collection filters to exact bucket and key pairs. It considers object ARNs and retains ambiguous writes with a warning that holds the review. It does not normalize encoded keys or infer new destinations. Use simple, unique keys. In `--all-s3` mode the reviewer preselects a directory and all its S3 records are retained. Level 1 measures only the four recognized upload operations below.

The collector accepts CloudTrail JSON files and gzip equivalents, excluding recognized digest files. Each input log or object answer is limited to 256 MiB before and after decompression. A CLI bundle is limited to 64 MiB. Use bounded exports. Duplicate JSON fields or invalid record containers stop collection. Digest validation belongs to the reviewer.

Save the complete S3 answer as `<run>.json`. Include the ETag, last modification time and object size or explicit part count. A multipart ETag suffix without a corroborating count is rejected. An incomplete, paginated or invalid part list is rejected. Fetch the full listing independently before reviewing a large upload. Use a version-specific query where possible.

The local `sources` manifest records hashes of the original log and object files. Bucket and key in the plan are **expected** values. Ordinary object answers may omit those identifiers. Preserve the command, account, key, version and capture time separately. A saved file can be edited or mislabeled. File hashes alone cannot prove authenticity.

## The three levels

### Level 1. Observed encryption

Claim: every upload request recorded in the supplied export used hybrid key exchange on the connection that ended at S3.

Checks:

1. Exact redeliveries of one event are collapsed. Two different records under one event ID hold the decision.
2. Upload requests are `PutObject`, `CreateMultipartUpload`, `UploadPart` and `CompleteMultipartUpload` data events.
3. A request is hybrid when `keyExchange` is `X25519MLKEM768` or `SecP256r1MLKEM768` and `tlsVersion` is `TLSv1.3`. It is classical when `keyExchange` is `x25519`, `secp256r1` or `secp384r1`. Anything else is unknown, including a missing `tlsDetails` and any call made by an AWS service.
4. Any classical or unknown upload request holds the decision. So does an export with no upload requests.

Level 1 reports coverage as "not assessed". It reports the number of scheduled uploads as absent, never as zero or as complete.

### Level 2. Corroborated coverage

The recorded requests used hybrid key exchange at S3. The scheduled runs, observed operations and S3 object facts agree. This corroborates coverage subject to the assumptions below.

Checks, in addition to level 1:

1. All five reviewer confirmations are true. See below.
2. The schedule is not empty. No two runs share a destination with overlapping windows.
3. Every write retained in the bundle falls on a scheduled destination inside that run's window. A write that matches no run holds the decision.
4. Object facts exist for every run, and the object time falls inside the scheduled window. For a single observed `PutObject` or multipart start, an absolute difference over five minutes from `LastModified` triggers review. This conservative local setting may flag a long-running request. It is not an AWS timing guarantee. Compare version IDs if both the S3 answer and final event report one.
5. For an object S3 holds as a single part: exactly one `PutObject` and no multipart requests.
6. For an object S3 holds in N parts: exactly one start, exactly one completion, one upload session, no repeated part number, and N distinct part numbers. Parts may run in parallel. No part can precede the start or follow completion by more than five seconds.
7. Every one of those requests has no recorded error, came from the scheduled principal in the scheduled account and Region, and is hybrid.
8. Any other write to the destination in the window holds the decision. Examples are an abort, a delete or a copy.

S3 part numbers need not be consecutive. Compare a full `ObjectParts.Parts` list or a logged `CompleteMultipartUpload.Part` list against observed numbers when available. A missing part can be named only from a known list. Inconsistent lists cause HOLD. At level 3 the client completion list contributes part numbers and ETags. Level 2 ignores receipts entirely.

A role session matches the schedule when the role behind it matches, so a new session name on every run is accepted.

Reads are counted and reported on their own line. They do not change the decision, because a download is a different transfer from the upload under review. A read over a classical connection is reported as a note.

### Level 3. Request-level verification

Every recorded upload request matches a client receipt by request ID. The client reports no retries. The completion list agrees with the S3 count and with part numbers when supplied.

Checks, in addition to level 2:

1. Receipts were supplied. Without them the decision is HOLD with the reason "level 3 requires client receipts". The review is not carried out at level 2 instead.
2. Each required request has exactly one receipt, and each receipt's request ID appears on exactly one log record of the same operation.
3. Every upload record of the run is claimed by a receipt.
4. No receipt shows a retry.
5. The completion list the client sent has as many entries as S3 reports parts, and each part's receipt carries the ETag the list names.
6. Where the log record carries an upload ID or part number, it equals the receipt's.

## Reviewer confirmations

From level 2 upward the bundle's `scope` must hold five true statements. An absent or false statement holds the decision.

| Key | The reviewer confirms that |
|---|---|
| `direct` | uploads reach S3 without a proxy that ends the TLS connection |
| `same_scope` | the schedule and destinations match the last agreed scope |
| `separate_custody` | no single party can rewrite the schedule, the log and the object facts |
| `settled` | the agreed waiting period for late log delivery has passed |
| `export_reviewed` | the trail's selectors cover the destinations and the export was not filtered |

## Decision rules that never bend

- The level is an input. Nothing in the code picks one.
- Missing evidence for the chosen level is a reason to hold, never a reason to drop to a lower level.
- Coverage is reported as established only together with a SUPPORTED decision at level 2 or 3.
- An unreadable or malformed input is an error with no decision. It is never treated as empty.
- Every reason the engine can give is listed in `REASONS`, and each has plain wording in the review report.

## Assumptions about AWS behavior

The [December 20 AWS pilot](VALIDATION_RECORD.md#what-the-pilot-tested) records which assumptions held for two uploads in one sandbox. The table below describes how the tool handles contrary evidence. Other clients, caller types and network paths still need testing.

| # | Assumption | Basis | If it is false |
|---|---|---|---|
| A1 | `UploadPart` data events carry `partNumber` and `uploadId` under `requestParameters`, and `CompleteMultipartUpload` carries `uploadId` | Both are query parameters of the request. [A sample published in 2016](https://dev.classmethod.jp/articles/redshift_access_s3_logging_use_cloudtrail/) shows `partNumber` | Level 2 returns HOLD with "part number not logged" or "upload ID missing or not unique". It never passes |
| A2 | `GetObjectAttributes` returns `ObjectParts.TotalPartsCount` for an object completed from a multipart upload, and a multipart ETag ends in a hyphen and the part count | [API reference](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObjectAttributes.html) | The collector refuses an answer whose ETag shows parts but has no count, or whose two values disagree |
| A3 | A finished object's `LastModified` falls inside the run's window. For a multipart upload it is the time the upload was started | [Object metadata](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingMetadata.html) | Level 2 returns HOLD with "object modified outside the window" |
| A4 | The request ID a client receives equals `requestID` in the matching CloudTrail record | [Request IDs](https://docs.aws.amazon.com/AmazonS3/latest/API/get-request-ids.html) | Level 3 returns HOLD with "missing event". Levels 1 and 2 are unaffected |
| A5 | `tlsDetails.keyExchange` is present on S3 data events for direct calls by IAM users and role sessions | [S3 user guide](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingEncryptionInTransit.PQ-TLS.html) | The request is unknown and holds every level |
| A6 | Clock differences between hosts do not invert the start, part and completion order by more than five seconds | [Record contents](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-event-reference-record-contents.html) say each host stamps its own events | Level 2 returns HOLD with "inconsistent operation times". The tolerance is one constant, `SKEW` |
| A7 | The completed part count gives a lower bound on successful part writes in the supported workflow. Replacements or unused parts can raise the number of requests. | [Multipart overview](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpuoverview.html) | Counts cannot establish part identity or exclude omitted attempts. Check part lists and receipts where available. |

[docs/AWS_VALIDATION.md](AWS_VALIDATION.md) describes how to test A1 to A6 in a sandbox.

## What the method cannot show

- **A transmission with no log record.** An attempt that failed before S3 logged it leaves nothing at level 2. Level 3 exposes it only if the client recorded a retry.
- **A part sent twice with one record removed.** If a part was uploaded over a classical connection and again over a hybrid one, and the classical record is missing from the export, the part count still agrees. Even a reviewer confirmation cannot rule out this omission.
- **Coordinated omission.** A party that controls the schedule, the trail and the object can make them agree.
- **Anything before a proxy** that ends TLS, and anything about downloads, restores, storage encryption or files encrypted before upload.
- **Runs that write many objects.** The schedule names one key per run.
- **An object that was overwritten since the run.** A later version may fall outside the window and cause HOLD. A replacement inside the window may escape detection if version information and events are missing. Use a dated key for each run, or review each run before the next one replaces it.

## Cases

All cases are fictional. C cases upload one object per run in a single request. M cases upload one object in 32 parts unless noted. The three letters give the decision at levels 1, 2 and 3: S for SUPPORTED, H for HOLD.

| Case | What it models | 1 2 3 |
|---|---|---|
| C01 | Ten runs. One classical request and one with no TLS details | H H H |
| C02 | Ten clean runs | S S S |
| C03 | Ten runs due. The export holds events for eight | S H H |
| C04 | Eight clean runs | S S S |
| C05 | Run seven's key written twice. Run eight's never, and its object does not exist | S H H |
| C06 | Two receipts carry the same request ID. The cloud record is complete | S S H |
| C07 | The reviewer has not confirmed a direct path | S H H |
| C08 | The reviewer has not confirmed the scope | S H H |
| C09 | One request has no TLS details | H H H |
| C10 | One classical request, and one run's event is missing | H H H |
| C11 | Events with no schedule | S H H |
| C12 | One request appears under two event IDs | S H H |
| M01 | Clean upload | S S S |
| M02 | The log record for part 17 is missing | S H H |
| M03 | Part 17 used a classical key exchange | H H H |
| M04 | The receipt for part 17 is missing. The cloud record is complete | S S H |
| M05 | The completion list names a different ETag for part 17 | S S H |
| M06 | The log says part 16 where the receipt says part 17 | S H H |
| M07 | The client retried part 17 once | S S H |
| M08 | Part 17 was sent by an AWS service, so it has no TLS details | H H H |
| M09 | The reviewer has not confirmed separate custody | S H H |
| M10 | The completion record is missing | S H H |
| M11 | Part 17 was also sent once over a classical connection | H H H |
| M12 | Three parts numbered 1, 5 and 14 | S S S |
| M13 | Part 16 sent twice. No record of part 17 in log or receipts | S H H |
| M14 | Receipts and log identical to M01. S3 reports 33 parts | S H H |
| M15 | The object was written again two hours after the window closed | S H H |
| M16 | Clean upload. A later download used a classical connection | S S S |

Cases C06, M04, M05 and M07 pass level 2 and hold level 3. They show what receipts add: each is an inconsistency in the client's own records that the cloud record cannot see. Cases C03, C05, C07, C08, C11, C12, M02, M06, M09, M10 and M13 to M15 pass level 1 and hold level 2. They show what coverage adds, and that level 1 asks the reviewer to confirm nothing.

## Related work

AWS documents [how to confirm the key exchange of a request in CloudTrail](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingEncryptionInTransit.PQ-TLS.html). The fermPlot project published [a runbook](https://github.com/sophieships/fermplot/blob/3d8b73035fd8477cc880eae203a3dc3400fb278d/docs/ops/hybrid-transport.md#L130-L140) for checking one scheduled backup and repeating the check, and [reported 34 data events for one nightly upload](https://github.com/sophieships/fermplot/issues/286#issuecomment-7435942290). This project adds the comparison against a schedule and against the object S3 holds, and the separation of what each kind of evidence supports. The fermPlot team has not evaluated it.
