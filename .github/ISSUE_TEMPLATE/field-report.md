---
name: Field report
about: Report a business trial, research reproduction or sandbox observation
title: "Field report: "
labels: field-report
---

Do not paste log records, bundles, receipts, account IDs, bucket names, object keys, principals or request IDs. Counts and field names are enough.

## Who ran it

Role and kind of organization. Say whether you have any connection to the maintainer.

## What did you test?

- Small business workflow, synthetic case comparison or authorized sandbox?
- Which decision did you need to make?
- Case IDs or number of runs, review level and commit:
- Expected result, actual decision and reason:
- What did you investigate or change as a result?

For a synthetic reproduction, skip the AWS details below. For a field study, report real observations and edited copies separately. Follow [SECURITY.md](https://github.com/cloudpayload/QuantumCheck/blob/main/SECURITY.md) for a suspected incorrect approval.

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

Record setup time and review time separately. Report CloudTrail event counts and any attributable costs if available.

## Anything that surprised you

Include results that count against the method.
