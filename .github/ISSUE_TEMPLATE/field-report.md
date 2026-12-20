---
name: Field report
about: Share the result of the AWS validation procedure or of a pilot
title: "Field report: "
labels: field-report
---

Do not paste log records, bundles, receipts, account IDs, bucket names, object keys, principals or request IDs. Counts and field names are enough.

## Who ran it

Role and kind of organization. Say whether you have any connection to the maintainer.

## Setup

- Date and AWS Region:
- Upload client and version (`aws --version`, SDK version or product name):
- QuantumCheck version:
- Object size, and the part count Amazon S3 reported:

## What `quantumcheck inspect` showed

- Operations and counts:
- Key exchange values:
- UploadPart events with `partNumber` and with `uploadId`:
- Events with `tlsDetails`:

## Decisions

| Bundle | Level 1 | Level 2 | Level 3 |
|---|---|---|---|
| Untouched evidence | | | |
| Control: one part record removed | | | |
| Control: synthetic classical observation | | | |

## Assumptions

For each assumption in `docs/METHOD.md`, say confirmed, contradicted or not tested.

## Effort and cost

Minutes spent, CloudTrail events delivered, and any charge you could attribute.

## Anything that surprised you

Include results that count against the method.
