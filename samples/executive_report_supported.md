# Hybrid TLS evidence review

> **SAMPLE. Generated from fictional data. This is not a record of any real customer or provider.**

|  |  |
|---|---|
| Prepared for | Example Manufacturing Co. |
| Prepared by | Example Managed Services |
| Date | 2026-12-20 |
| Subject | Scheduled uploads to Amazon S3 |
| Review period (UTC) | 2026-12-10T02:00:00Z to 2026-12-10T03:00:00Z |
| Level of review | 2 of 3, Corroborated coverage |

Hybrid key exchange combines classical and post-quantum methods. This review checks the TLS connection that ends at Amazon S3.

## Result

**Scheduled uploads matched the log and S3 object checks.**

The recorded upload requests used hybrid key exchange on the S3 connection. The schedule, observed operations and S3 object facts agree for each run.

A part count alone cannot prove which parts were included. Cannot see a transmission that left no log record, such as an attempt that never reached S3. Does not cover a connection that ends at a proxy, or any download.

| Level | What it establishes | Result | Basis |
|---|---|---|---|
| 1. Observed encryption | Key exchange on recorded requests. No statement about uploads missing from the log. | Supported | 34 of 34 recorded upload requests used hybrid key exchange. |
| 2. Corroborated coverage | Schedule, recorded operations and S3 object facts agree. | Supported | 1 of 1 scheduled uploads matched the technical checks. |
| 3. Request-level verification | Each logged request also matches a client receipt. | Not requested |  |

## At a glance

| Measure | Result |
|---|---|
| Scheduled uploads in scope | 1 |
| Scheduled uploads matching the technical checks | 1 of 1 |
| Part uploads matched against S3 counts | 32 of 32 |
| Upload requests found in the cloud log | 34 |
| Using hybrid post-quantum key exchange | 34 of 34 |
| Using classical key exchange | 0 |
| Key exchange unknown | 0 |
| Coverage of scheduled uploads at this level | Established for every scheduled upload |

## Evidence used

| Source | Expected custodian | Status |
|---|---|---|
| Cloud log (AWS CloudTrail data events) | Customer or separate audit team | Used |
| Agreed schedule | Customer | Used |
| Amazon S3 object facts | Amazon S3, collected by the reviewer | Used |
| Uploader receipts | Upload operator | Supplied, not evaluated at this level |

## What this review does not cover

- Whether a backup completed, is intact, or can be restored.
- Connections that end at a proxy before reaching Amazon S3.
- Encryption of the files themselves, before upload or in storage.
- Activity outside the supplied evidence and review period.
- Any requirement to be met under a law, contract or standard. This is an evidence review, not a certification.

*Produced with QuantumCheck 0.4.0. Keep the evidence and this report private.*
