[![QuantumCheck | Post-quantum readiness for AWS, for small businesses and their IT providers](docs/quantumcheck.svg)](https://cloudpayload.github.io/QuantumCheck/)

# How was your last backup protected?

Last night’s payroll backup says **Complete**. Can your IT provider show whether the transfer used protection designed to withstand future quantum attacks?

QuantumCheck helps small businesses and managed service providers (MSPs) check what happened on the way to Amazon S3. See which transfers used hybrid post-quantum protection, trace a concern to a likely application and give the person who runs it a specific next step.

[![Join the QuantumCheck Pilot](docs/join-quantumcheck-pilot.svg)](https://quantumcheck-pilot.ss2usa.chatgpt.site/)

**[Explore the interactive demo](https://cloudpayload.github.io/QuantumCheck/#demo)** · **[Open the sample AWS report](https://cloudpayload.github.io/QuantumCheck/report.html)** · **[Read the pilot guide](docs/AWS-PILOT.md)**

The demo and sample report use fictional data. You can open both without a sign-in, installation or AWS account. The free AWS pilot download requires email verification.

## Which application would you check first?

Imagine you have time to review one job before the next backup window. Here is what the [fictional AWS report](https://cloudpayload.github.io/QuantumCheck/report.html) shows.

| Job | What the records show | What to do next |
| --- | --- | --- |
| **Payroll backup** | Both requests were encrypted. Only one used hybrid protection. | **Start here.** Ask the backup provider what changed between runs. Check the software and its settings, then repeat the job with test data. |
| **Photo archive** | The one request we saw used hybrid protection. | Confirm it was the transfer you meant to check. |
| **Invoice export** | No transfer could be confidently linked to this job. | Ask for the last run time and destination before recommending an upgrade. |

Hybrid protection combines a traditional method with a post-quantum method when a connection starts. It matters for records such as payroll files that may need to stay private for years. Someone who saves encrypted traffic today may be able to read it with a future quantum computer.

## Choose your starting point

| | AWS pilot · 1.3.0 | Open-source review · 0.4.2 |
| --- | --- | --- |
| **Best for** | An IT provider checking an AWS account | A team verifying scheduled uploads against its own records |
| **Get it** | [Download the separate pilot](https://quantumcheck-pilot.ss2usa.chatgpt.site/) · Python 3.11+ | [Use the source in this repository](https://github.com/cloudpayload/QuantumCheck/tree/main) · Python 3.10+ |
| **Start offline** | `python3 QuantumCheck.pyz aws --demo` | `python3 -m quantumcheck case C03 --level 2` |
| **Result** | Local HTML reports with findings, likely owners and actions | A decision with supporting evidence and reasons for any hold |

### Check an AWS account with the pilot

After downloading `QuantumCheck.pyz`, sign in to an AWS account you are authorized to review. Run this in the download folder.

```sh
python3 QuantumCheck.pyz aws
```

The standard check is read-only. It uses your local AWS credentials and writes the reports on your computer. The pilot page never needs your AWS credentials or logs. AWS request and data retrieval charges may apply.

| What the pilot examines | What you can learn |
| --- | --- |
| **Amazon S3 and CloudTrail** | Which sampled upload and download requests used hybrid protection, used traditional protection only or lacked enough detail. See where logging may miss activity. |
| **Lambda, EC2 and applications you identify** | Which workload likely sent a request, when to review software or settings, and how to test the change. A [private application map](docs/AWS-PILOT.md#give-the-job-a-familiar-name) can add job names and owners. |
| **CloudFront, load balancers and API Gateway** | Whether selected connection policies can offer post-quantum protection. A supported setting alone cannot confirm what a visitor used. |
| **RDS, ACM and KMS** | An inventory of database instances, certificates and keys for follow-up. The list alone cannot tell you to rotate a key. |

**Read the coverage notes first.** By default the pilot samples up to 120 eligible CloudTrail files over seven days in one account. Shared roles can obscure the application. A clean sample cannot establish that every transfer was recorded or that the whole business is protected.

## Why a perfect score can miss a record

In a [live AWS sandbox test](docs/VALIDATION_RECORD.md), two files generated 35 upload requests. One file had 32 parts. The maintainer removed one part record from a **copy** of the log and repeated the review.

| Evidence reviewed | Hybrid requests | Hybrid share | Parts accounted for |
| --- | ---: | ---: | ---: |
| Original AWS records | 35/35 | 100% | 32/32 |
| Copy with one record removed | 34/34 | 100% | 31/32 |

Both percentages are correct. Only the comparison with the file in S3 reveals the missing record. That is a reason to investigate. It does not establish that a backup failed or that someone stole data.

**[Try the schedule experiment](https://cloudpayload.github.io/QuantumCheck/sample.html)** · [See the AWS test](https://cloudpayload.github.io/QuantumCheck/pilot.html) · [Download the findings (PDF)](samples/AWS_Pilot.pdf)

## Try it with your team

- **Business owners** · [Take this one-page example](samples/QuantumCheck_Sample.pdf) to your IT provider. Ask them to match a recent backup to its records and explain what they could verify.
- **IT teams and MSPs** · [Try one job](docs/AWS-PILOT.md) with permission. Tell us which recommendation you acted on and what was unclear.
- **Security researchers** · [Reproduce the results](docs/RESEARCH.md), test the assumptions and [share your findings](.github/ISSUE_TEMPLATE/field-report.md).

[Give pilot feedback](https://github.com/cloudpayload/QuantumCheck/issues/new?template=pilot-feedback.md) using fictional examples or aggregate counts. Issues are public. Keep reports, account IDs, customer names, logs and credentials private. Follow the [security policy](SECURITY.md) for sensitive issues.

## Open-source documentation

**Version 0.4.2.** The code in this repository reviews local evidence. The AWS pilot commands above use the separate 1.3.0 download.

[Business walkthrough](docs/PILOT.md) · [Method](docs/METHOD.md) · [AWS validation](docs/AWS_VALIDATION.md) · [Logging costs](docs/COSTS.md) · [Example results](samples/results.csv)

<details>
<summary><strong>Reproduce the AWS sandbox experiment and run the example cases</strong></summary>

The [December 20 validation](docs/VALIDATION_RECORD.md) used QuantumCheck 0.4.1. Level 1 was **SUPPORTED**. Both jobs matched and all six delivered logs and four digests passed integrity checks. Level 2 stayed on **HOLD** because five reviewer confirmations, including independent custody, were open. Level 3 was outside the test.

Run the [synthetic replay](examples/pilot_replay.py) from the repository root with Python 3.10 or later. It uses fictional data and needs no AWS account.

```sh
python3 -m examples.pilot_replay
```

## Try the same log against two schedules

From the repository root, use Python 3.10 or later. The examples run locally without AWS credentials, an agent or third-party packages.

```sh
python3 -m quantumcheck case C03 --level 2
python3 -m quantumcheck case C04 --level 2
```

**C03 returns HOLD.** Eight of ten scheduled uploads have matching evidence. The ninth and tenth runs have no corresponding log events. **C04 returns SUPPORTED.** The same eight events match all eight planned runs and their S3 object records. Both cases show 100% hybrid key exchange among recorded requests.

[Open the business report](samples/scheduled_uploads.md) to see the dates and suggested next steps. [Reproduce the comparison](docs/RESEARCH.md) to inspect how the inputs differ.

## What happens when one upload takes many requests?

Case M02 models one archive stored in 32 parts. The log shows a start, 31 part uploads and a completion. Here is what each level can establish.

```sh
python3 -m quantumcheck case M02 --level 1
python3 -m quantumcheck case M02 --level 2
python3 -m quantumcheck case M02 --level 3
```

| Review | What the same evidence says |
|---|---|
| **1. Observed encryption** | **SUPPORTED.** All 33 logged upload requests used hybrid key exchange on the connection to S3. |
| **2. Corroborated coverage** | **HOLD.** The schedule calls for one upload. S3 reports 32 parts. Only 31 distinct part uploads appear in the log. |
| **3. Request-level verification** | **HOLD.** The client's completion list identifies part 17. Its receipt has no matching event. |

S3 [allows nonconsecutive part numbers](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpuoverview.html). At level 2 in this example, the object provides a count only. QuantumCheck leaves the missing number open until a list supports it.

Run all cases or generate the ten-night report locally.

```sh
mkdir -p work
python3 -m quantumcheck cases
python3 -m quantumcheck example C03 > work/example.json
python3 -m quantumcheck report work/example.json --level 2 \
  --organization "Example Manufacturing" --reviewer "Internal IT" --format html > work/example.html
python3 -B -m unittest discover -s tests -t .
```

## Why the schedule matters

[AWS documents the TLS key exchange field in CloudTrail](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingEncryptionInTransit.PQ-TLS.html). It tells you what S3 observed on a request. A schedule adds a separate count of the uploads your team expected.

In case C01, eight of ten uploads show hybrid exchange, one is classical and one is unknown. Remove the last two records and the observed share rises from 80% to 100%. In C03, the schedule still shows ten uploads due. Compare C03 with C04 to see why the distinction matters.

| Case | What the evidence holds | Hybrid / recorded | Uploads linked | Parts matched / in object | Level 1 | Level 2 | Level 3 |
|---|---|---:|---:|---:|---|---|---|
| C03 | Ten uploads due, events for eight | 8/8 | 8/10 | | SUPPORTED | HOLD | HOLD |
| C04 | Eight uploads due, all present | 8/8 | 8/8 | | SUPPORTED | SUPPORTED | SUPPORTED |
| C05 | One key written twice, one never | 8/8 | 6/8 | | SUPPORTED | HOLD | HOLD |
| M01 | Clean upload in 32 parts | 34/34 | 1/1 | 32/32 | SUPPORTED | SUPPORTED | SUPPORTED |
| M02 | One part record missing | 33/33 | 0/1 | 31/32 | SUPPORTED | HOLD | HOLD |
| M10 | Completion record missing | 33/33 | 0/1 | 32/32 | SUPPORTED | HOLD | HOLD |
| M13 | Part 16 appears twice, only 31 distinct parts | 34/34 | 0/1 | 30/32 | SUPPORTED | HOLD | HOLD |
| M14 | Receipts and log agree, S3 reports 33 parts | 34/34 | 0/1 | 32/33 | SUPPORTED | HOLD | HOLD |
| M04 | Cloud record complete, one receipt missing | 34/34 | 1/1 | 32/32 | SUPPORTED | SUPPORTED | HOLD |
| M07 | Cloud record complete, client retried once | 34/34 | 1/1 | 32/32 | SUPPORTED | SUPPORTED | HOLD |
| M16 | Clean upload, later download over classical TLS | 34/34 | 1/1 | 32/32 | SUPPORTED | SUPPORTED | SUPPORTED |

The table shows technical matches at level 2. A separate custody or scope concern can still put the whole review on hold. [See all 28 cases](samples/results.csv) or [read the assumptions and prior work](docs/METHOD.md).

</details>

## Review local evidence

<details>
<summary><strong>Collect logs, match scheduled uploads and interpret the result</strong></summary>


For a first look at an export you already limited to the right scope, use level 1.

```sh
python3 -m quantumcheck collect --all-s3 --logs work/logs --out work/observed.json
python3 -m quantumcheck review work/observed.json --level 1
```

For scheduled coverage, use one planned key per run in an S3 general purpose bucket. Save the schedule in advance and preserve the trail independently. An authorized team member needs access to gather the AWS evidence, even though the review itself runs offline. Collect a complete `GetObjectAttributes` answer for each finished object. Verify the bucket, key and version when you collect it. The filename alone cannot establish provenance.

```sh
python3 -m quantumcheck collect --plan work/plan.json --logs work/logs \
  --objects work/objects --scope work/scope.json --out work/bundle.json
python3 -m quantumcheck inspect work/bundle.json
python3 -m quantumcheck review work/bundle.json --level 2
python3 -m quantumcheck report work/bundle.json --level 2 \
  --organization "Organization name" --reviewer "Review team" > work/report.md
```

- `collect` reads local `.json` and `.json.gz` CloudTrail files. It records file hashes, keeps events for planned destinations across the supplied time range, and flags unresolved writes. Choose a new output file for each review.
- Level 2 requires the reviewer to confirm the direct connection, stable scope, independent custody, settled delivery and reviewed export. These are human statements. The program cannot authenticate them.
- Level 3 adds `--receipts work/receipts.json` to collection and `--level 3` to review. The optional [example uploader](examples/level3_upload.py) sends real data to S3 using boto3. Use only synthetic files in an authorized test account.
- `review` exits with 0 for SUPPORTED, 1 for HOLD and 2 for input errors. A missing evidence source never lowers the requested level. `case` and `report` return 0 when they successfully produce output, even on HOLD.

The [AWS validation walkthrough](docs/AWS_VALIDATION.md) covers evidence collection. Compare the [missing part report](samples/executive_report_hold.pdf) with the [matching evidence report](samples/executive_report_supported.pdf). For a local command-line installation, use `python3 -m pip install .` in an isolated environment.

## What the result means

**SUPPORTED** means the supplied evidence passed the selected checks. **HOLD** means review the findings before making that claim. Keep backups running. A missing event alone says nothing about whether the backup succeeded.

- The measurement covers the TLS connection ending at S3. A TLS-terminating proxy, an AWS service caller, or a missing key exchange field can limit what you know. Client-side encryption and storage encryption require separate review.
- A count alone cannot prove part identity. Attempts missing from every source, including retries or overwritten parts, may escape detection. Report reads separately. The tool cannot establish restorability, regulatory compliance or organization-wide post-quantum readiness.
- The tool runs locally. CloudTrail data events, storage, S3 requests and reviewer time can cost money. Use the [cost worksheet](docs/COSTS.md) to estimate the logging portion.
- Keep evidence private, including `inspect` output, names in reports and client identifiers. Use fictional records when [reporting a problem](SECURITY.md).

</details>

## Validation and contributing

The 28 cases document expected behavior using synthetic data. One [maintainer-run AWS pilot](docs/VALIDATION_RECORD.md) established interoperability for the tested setup. Field accuracy, independent replication and typical review time remain open questions. IT teams can [try one job](docs/PILOT.md). Security researchers can [test the method](docs/RESEARCH.md) and [share counts and findings](.github/ISSUE_TEMPLATE/field-report.md), including negative results. Never post private evidence.

Created by **Saurabh Srivastava**. Developed with AI assistance. See [contributing](CONTRIBUTING.md), [changes](CHANGELOG.md), [citation](CITATION.cff) and [notice](NOTICE). Licensed under [Apache 2.0](LICENSE).
