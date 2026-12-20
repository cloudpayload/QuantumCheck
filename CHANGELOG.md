# Changelog

## 0.4.0

Initial QuantumCheck technical preview.

- Compare scheduled S3 uploads against CloudTrail events, object metadata and optional uploader receipts at three explicit review levels.
- Compare supplied multipart lists and counts, including sparse part numbers. Identify a missing number only when evidence supports it.
- Flag uncertain write destinations, inconsistent versions and object times. Reject incomplete object listings and malformed log files.
- Offer a logs-only review and keep receipt checks exclusive to level 3.
- Record source file hashes, refuse to overwrite bundles and mark generated examples as fictional in customer reports.
- Include 28 synthetic cases, sample reports, automated tests and a field validation guide.

No live AWS result is claimed.
