# Can the same log support two different coverage decisions?

**SAMPLE. Generated from fictional data.** QuantumCheck 1.0.1. The examples below use the bundled fixtures. No AWS account or independent field data was used.

## Result

C03 and C04 have identical log records. Both show eight hybrid requests out of eight. In C03 the schedule and S3 inventory contain two additional runs with no matching log events. The review stays open for those dates. C04 has evidence for all eight expected uploads.

| Case | Change or control | Hybrid / logged | Matched / planned at level 2 | Level 1 | Level 2 | Level 3 |
|---|---|---:|---:|---|---|---|
| C03 | Ten runs due, eight logged | 8/8 | 8/10 | SUPPORTED | HOLD | HOLD |
| C04 | Eight runs due, same log | 8/8 | 8/8 | SUPPORTED | SUPPORTED | SUPPORTED |
| M01 | Complete 32-part control | 34/34 | 1/1 | SUPPORTED | SUPPORTED | SUPPORTED |
| M14 | Object reports 33 parts | 34/34 | 0/1 | SUPPORTED | HOLD | HOLD |
| M04 | Part 17 receipt missing | 34/34 | 1/1 | SUPPORTED | SUPPORTED | HOLD |
| M09 | Independent custody unconfirmed | 34/34 | 1/1 | SUPPORTED | HOLD | HOLD |
| M13 | Part 16 repeated | 34/34 | 0/1 | SUPPORTED | HOLD | HOLD |

## What changes the conclusion?

- **Changing the object count** in M14 reveals a shortfall even though all 34 recorded requests used hybrid key exchange.
- **Removing one receipt** in M04 changes only level 3. The schedule, cloud log and object metadata still agree.
- **Removing the custody confirmation** in M09 leaves one technical match out of one. The overall review stays on HOLD because the independence of the evidence remains unconfirmed.
- **Repeating a part number** in M13 preserves the request total but leaves only 31 distinct part numbers for a 32-part object.

The cases establish what the implementation does with these inputs. A missing log record does not identify the key exchange on the missing request. No field accuracy, time savings or backup recoverability is inferred.

[Reproduce the comparisons](../docs/RESEARCH.md) · [All 28 cases as CSV](results.csv) · [Method and limits](../docs/METHOD.md)
