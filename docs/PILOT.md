# Field test for a managed service provider

**Decision to test.** Does a reviewer who uses this tool catch a missing or repeated request that a careful manual review misses, at a review time the provider can afford?

Nobody has run this test. It is written so that an independent provider can run it without the maintainer and publish the outcome either way.

## Choose one suitable workflow

Start at level 2 with one customer job that writes one object per run to an S3 general purpose bucket under a key you can name in advance, such as a nightly database dump or archive. Leave the upload client exactly as it is. A product that writes many objects with unpredictable names can be reviewed at level 1 only in this version. Say so to the customer instead of stretching the method.

Move to level 3 only for a client you can instrument without changing which client does the uploading. A receipt from a test harness describes the harness.

## Establish custody before the run

| Input | Source and control | What to check |
|---|---|---|
| Schedule | The customer keeps the dated scheduler export and a record of the agreed scope. Scheduler administrators can edit a live schedule | Freeze each run's destination, principal and UTC window before the run. Compare with the prior scope |
| Cloud log | The customer or a separate audit team owns the trail and retrieves the files. Trail administrators can change selectors | Check the account, Region and selectors, and any change to them in the period. Keep the delivered files. [Validate them](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html) |
| Object facts | Amazon S3 answers. The reviewer asks, with read access to the object | Ask after the window closes. Save the whole answer |
| Receipts, level 3 only | The upload operator captures them. The operator can edit them | Preserve failures and every attempt. Keep an independent copy |

Log file validation shows that delivered files were not changed. It does not show that the selectors matched every event or that an export is complete. The tool records the reviewer's confirmations and cannot authenticate them. If one party can rewrite the schedule, the log and the object, leave `separate_custody` false.

## Rehearse with fictional data

```sh
quantumcheck example M01 > clean.json
quantumcheck example M02 > missing.json
quantumcheck review clean.json --level 2      # exit code 0, SUPPORTED
quantumcheck review missing.json --level 1    # exit code 0, SUPPORTED: observed only
quantumcheck review missing.json --level 2    # exit code 1, HOLD
quantumcheck report missing.json --level 2 --customer "Example" --provider "Example" --sample
```

Exit codes are 0 for SUPPORTED, 1 for HOLD and 2 for an input error. A review without `--level` is refused.

## The bundle

| Key | Content |
|---|---|
| `scope` | The five confirmations: `direct`, `same_scope`, `separate_custody`, `settled`, `export_reviewed`. Each is `true` or `false`. Anything but `true` holds levels 2 and 3 |
| `plan` | One entry per run: `run`, `bucket`, `key`, `account`, `region`, `principal`, and `start` and `end` in UTC ending in Z. `account` is the ID CloudTrail records as `recipientAccountId`. `principal` is an IAM user ARN, a role ARN or an exact session ARN |
| `objects` | One entry per run that produced an object: `run`, `parts` and `modified`, with `part_numbers` and `version` when available. `collect` builds these from saved `get-object-attributes` answers |
| `logs` | The CloudTrail event objects for the scheduled destinations. `collect` builds this from delivered log files |
| `receipts` | Optional. One per successful request, from `quantumcheck.receipts.from_response`. Needed for level 3 |
| `sources` | Written by `collect`: file names, SHA-256 hashes and counts |

Use exact, simple keys for a first trial. Identifiers are compared literally. Use one account and a dedicated destination. Do not assume support for multi-account trails, replication, copy operations or runs that write several objects.

## Validate on real data first

Run [AWS_VALIDATION.md](AWS_VALIDATION.md) once in a test account before touching a customer workflow. Record which assumptions held, how long the review took and any additional charges.

## Compare against manual review

1. Collect evidence for at least 20 real runs. Keep the untouched bundles.
2. Have someone other than the reviewers prepare labeled working copies. Leave some untouched. In the others remove a part record, repeat a part, remove the completion record, add an earlier classical attempt or replace the object after the window. Record the expected decision for each copy before anyone reviews it.
3. Assign each copy at random to careful manual review or to tool-assisted review. Each reviewer sees a copy once.
4. For each review, record the decision, the minutes spent and whether the reviewer found the planted problem.
5. Count missed problems, unnecessary holds, unresolved cases and minutes per review for each arm. Record the actual logging and setup costs.

## Report the result

The first useful result is an independent reviewer documenting a decision that changed, or a measured reduction in review time at the same accuracy. If a simple checklist performs as well, publish that. Obtain the customer's permission before sharing anything, share counts only, and file a field report from the issue templates.
