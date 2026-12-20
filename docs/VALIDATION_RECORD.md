# Validation record

**No validation against a live AWS account has been recorded.** Every result in this repository comes from synthetic data.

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

| Bundle | Level 1 | Level 2 | Level 3 | Reasons |
|---|---|---|---|---|
| Untouched evidence, custody as it really was | | | | |
| Control: one part record removed | | | | |
| Control: synthetic classical observation | | | | |

Anything unexpected:

## Entries

None yet.
