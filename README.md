![QuantumCheck | PQC checks for AWS S3, for small businesses and security researchers](docs/quantumcheck.svg)

# QuantumCheck Community 1.0.1 | PQC checks for AWS S3

**Your payroll backup says “Complete.” How was it protected on the way to the cloud?**

QuantumCheck helps small and midsize businesses check **post-quantum cryptography (PQC)** use in AWS S3 transfers. It reads AWS CloudTrail records to show which sampled requests used hybrid post-quantum TLS, where protection varied, and where evidence is missing. See what to ask your IT provider first.

![Community 1.0.1 demo with fictional data. Only one of two payroll backup requests used post-quantum protection.](docs/QuantumCheck-Community-1.0.1.gif)

[![Download Community 1.0.1 ZIP](docs/download-community.svg)](https://github.com/cloudpayload/QuantumCheck/releases/download/v1.0.1/QuantumCheck-Community-1.0.1.zip)

**Free and open source · No email required · Runs on your computer**

[Download the five-question owner check](https://github.com/cloudpayload/QuantumCheck/releases/download/v1.0.1/Owner-Check.html) · [Download a sample report](https://github.com/cloudpayload/QuantumCheck/releases/download/v1.0.1/Sample-Report.html) · [Release notes and checksums](https://github.com/cloudpayload/QuantumCheck/releases/tag/v1.0.1)

## What does PQC mean here?

**PQC stands for post-quantum cryptography:** cryptographic methods designed to resist attacks from future quantum computers. Hybrid PQC combines a traditional key exchange method with a post-quantum method when a TLS connection starts.

QuantumCheck reviews AWS evidence of these connections to Amazon S3. Results cover the sampled connections and available evidence; they do not certify that an entire business is quantum-safe.

## Which application would you check first?

Here’s what a small business sees in the demo. It uses fictional data.

| Application | What the records show | What to do next |
| --- | --- | --- |
| **Payroll backup** | Both requests were encrypted. Only one used the added protection. | **Start here.** Ask why the two connections differed before paying for an upgrade. |
| **Invoice export** | No matching request appeared. | Confirm when the job ran and whether AWS recorded it. |
| **Photo archive** | The one request in the sample used the added protection. | Check that it belongs to the backup you meant to review. |

Payroll records can stay sensitive for years. Someone who saves encrypted traffic today could try to read it later with a future quantum computer. An upgrade tomorrow cannot change a copy already collected.

## Start with one backup

**If someone else manages your IT**, open `Owner-Check.html` in your browser. Answer five questions about a recent transfer and copy a question for your provider. No AWS access or software installation is needed. The checklist uses your answers and makes no AWS calls.

> Could you check Friday’s payroll backup and show me the records for that transfer? Did every part use the added protection? Please flag anything you couldn’t verify.

**If you manage AWS**, extract the [Community ZIP](https://github.com/cloudpayload/QuantumCheck/releases/download/v1.0.1/QuantumCheck-Community-1.0.1.zip). With Python 3.11 or newer and an authorized AWS sign-in, run this command in the extracted folder.

```sh
python3 QuantumCheck.pyz aws
```

Open the private HTML report saved on your computer. It lists the applications it could identify, the records behind each finding and the next step. Check delivery warnings separately. A failed attempt may have succeeded on retry.

**Want to try it without AWS?** Run the same review on the built-in example.

```sh
python3 QuantumCheck.pyz aws --demo
```

<details>
<summary><strong>What can QuantumCheck read, and what will it cost?</strong></summary>

The default review checks one AWS account and samples up to 120 eligible CloudTrail log files from the last seven days. It reads AWS settings and existing logs. It does not change AWS resources, upload your report or open the business files you backed up. AWS may charge for requests, retrieval or key use. Check costs before enabling additional logging.

One file can generate many requests. An application counts as consistent only when every request matched to it in the sample shows the added protection. A missing record leaves a question open. This check cannot verify every transfer, detect a break-in or certify your whole business.

Use `--redact` to generate a masked report and review it before sharing. Never post private logs or credentials. [Read permissions and setup](docs/COMMUNITY.md) · [Estimate logging costs](docs/COSTS.md)

</details>

<details>
<summary><strong>Running from a source checkout?</strong></summary>

The GitHub source archive contains the code. The Community ZIP above also includes the portable launcher and AWS libraries. For a source checkout, use Python 3.11 or newer in a virtual environment.

```sh
python3 -m pip install '.[aws]'
python3 -m quantumcheck aws
```

The offline example runs without AWS libraries or credentials using `python3 -m quantumcheck aws --demo`.

</details>

## When to use the Advanced Pilot

Community shows all its results without registration. If you need a plan for your IT provider, the **Advanced Pilot 1.4.2** adds a broader review.

| Your question | Where to start |
| --- | --- |
| Which S3 transfers used the added protection? | **Community** reviews recorded uploads and downloads and identifies likely applications. |
| Are any scheduled uploads missing from the records? | **Community** compares your own schedule with the evidence you supply. [Try the schedule check](docs/PILOT.md). |
| Which updates should we test, and can visitors reach our site without encryption? | **Advanced Pilot** recommends checks for software and supported AWS website settings. |
| What should we send our IT provider? | **Advanced Pilot** compares provider answers with AWS evidence, drafts one message and exports an application and cryptographic inventory. |

[![Advanced Pilot demo with fictional payroll data, a message for IT and a preview of future commercial features. Click to start your free 30-day evaluation.](docs/QuantumCheck-Advanced-Pilot-Pitch.gif)](https://quantumcheck.regulateaiml.com)

[![Join the Advanced Pilot](docs/join-quantumcheck-pilot.svg)](https://quantumcheck.regulateaiml.com)

**Try the Advanced Pilot free for 30 days.** Verify your email to download it for Mac, Windows or Linux. Your trial starts with your first download. No credit card required.

[Preview the Pilot’s fictional business report](https://cloudpayload.github.io/QuantumCheck/report.html) · [Read the Pilot guide](docs/AWS-PILOT.md)

## Why a 100% PQC score can miss a record

In a [maintainer-run AWS sandbox test](docs/VALIDATION_RECORD.md), two files generated 35 upload requests. The larger file had 32 parts. Removing one part record from a **copy** of the log left the percentage unchanged.

| Evidence reviewed | Requests with hybrid PQC | Share | Parts accounted for |
| --- | ---: | ---: | ---: |
| Original AWS records | 35/35 | 100% | 32/32 |
| Copy with one record removed | 34/34 | 100% | 31/32 |

The percentage only describes the requests still in the log. Comparing the log with the expected upload and the file in S3 revealed the missing record.

[Try the schedule experiment](https://cloudpayload.github.io/QuantumCheck/sample.html) · [See the AWS test](https://cloudpayload.github.io/QuantumCheck/pilot.html) · [Download the findings (PDF)](samples/AWS_Pilot.pdf)

## Help another small business

Did the report change what you asked your provider? [Share what helped or what was unclear](https://github.com/cloudpayload/QuantumCheck/issues/new?template=field-report.md). Use fictional examples or aggregate counts only. GitHub issues are public. For sensitive findings, follow the [security policy](SECURITY.md).

## Open-source documentation

**Version 1.0.1.** Community includes the original offline review commands. Earlier static example reports retain the version that generated them. The earlier sandbox test validated the original method. Independent validation of the Community AWS scan is still open.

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
