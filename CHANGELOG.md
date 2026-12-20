# Changelog

## 0.4.1

- Add a walkthrough for small and midsize businesses, including a fictional ten-night S3 review with two missing log records.
- Add a security research guide and a comparison report backed by automated tests.
- Introduce `--organization` and `--reviewer` as report labels. Existing `--customer` and `--provider` commands still work.
- Clarify the limits and follow-up steps in reports. The review rules and the results of all 28 cases are unchanged.

## 0.4.0

Initial QuantumCheck technical preview.

- Compare scheduled S3 uploads against CloudTrail events, object metadata and optional uploader receipts at three explicit review levels.
- Compare supplied multipart lists and counts, including sparse part numbers. Identify a missing number only when evidence supports it.
- Flag uncertain write destinations, inconsistent versions and object times. Reject incomplete object listings and malformed log files.
- Offer a logs-only review and keep receipt checks exclusive to level 3.
- Record source file hashes, refuse to overwrite bundles and mark generated examples as fictional in customer reports.
- Include 28 synthetic cases, sample reports, automated tests and a field validation guide.

No live AWS result is claimed.
