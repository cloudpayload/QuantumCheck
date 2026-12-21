# Hybrid TLS evidence review

> **SAMPLE. Generated from fictional data. For demonstration only.**

|  |  |
|---|---|
| Prepared for | Example Manufacturing Co. |
| Prepared by | Internal IT |
| Date | 2026-12-20 |
| Subject | Scheduled uploads to Amazon S3 |
| Review period (UTC) | 2026-12-10T02:00:00Z to 2026-12-19T03:00:00Z |
| Level of review | 2 of 3, Corroborated coverage |

This review checks whether the TLS connection to Amazon S3 used both classical and post-quantum key exchange.

## Result

8 of 10 scheduled uploads matched the technical checks. 8 of 8 recorded upload requests showed hybrid key exchange.

**HOLD. We cannot confirm this yet. 2 findings need review.**

Keep your backups running. Check the findings below before reporting coverage. This result cannot establish whether a backup succeeded.

An unlogged attempt can escape detection. A part count alone cannot identify the individual parts. This level excludes downloads and connections that end at a proxy.

## What needs attention

| Scheduled upload | Where | Finding | Next step |
|---|---|---|---|
| job-9 (2026-12-18) | Upload request | No log record was found for this upload. | Compare the job history, object version and original trail for this date. |
| job-10 (2026-12-19) | Upload request | No log record was found for this upload. | Compare the job history, object version and original trail for this date. |

## Counts and coverage

| Measure | Result |
|---|---|
| Scheduled uploads in scope | 10 |
| Scheduled uploads matching the technical checks | 8 of 10 |
| Upload requests found in the cloud log | 8 |
| Using hybrid post-quantum key exchange | 8 of 8 |
| Using classical key exchange | 0 |
| Key exchange unknown | 0 |
| Coverage of scheduled uploads at this level | Not established |

## Review levels

| Level | What it checks | Result | Basis |
|---|---|---|---|
| 1. Observed encryption | Key exchange on recorded requests. No statement about uploads missing from the log. | Supported | 8 of 8 recorded upload requests used hybrid key exchange. |
| 2. Corroborated coverage | Schedule, recorded operations and S3 object facts agree. | Open | 8 of 10 scheduled uploads matched the technical checks. |
| 3. Request-level verification | Each logged request also matches a client receipt. | Not requested |  |

## Evidence used

| Source | Expected custodian | Status |
|---|---|---|
| Cloud log (AWS CloudTrail data events) | Log owner or independent audit team | Used |
| Agreed schedule | Job owner | Used |
| Amazon S3 object facts | Amazon S3, collected by the reviewer | Used |
| Uploader receipts | Upload operator | Supplied, not evaluated at this level |

## What this review does not cover

- Whether a backup completed, is intact, or can be restored.
- Connections that end at a proxy before reaching Amazon S3.
- Encryption of the files themselves, before upload or in storage.
- Activity outside the supplied evidence and review period.
- Any requirement to be met under a law, contract or standard. This is an evidence review, not a certification.

*Produced with QuantumCheck 0.4.2. Keep the evidence and this report private.*
