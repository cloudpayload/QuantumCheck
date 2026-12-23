# Run a Community review

Choose the most useful starting point.

| Goal | What to use |
| --- | --- |
| I manage the business and do not have AWS access | Open `Owner-Check.html` from the extracted download or save the [offline questionnaire](../quantumcheck/owner_check.html) and open it in a browser. |
| I want to see the report before signing in | Open `Sample-Report.html` or run `python3 QuantumCheck.pyz aws --demo`. |
| I have authorized AWS access | Sign in locally, then run `python3 QuantumCheck.pyz aws`. |
| I have a list of expected backups | [Prepare an evidence bundle](PILOT.md) and run `python3 QuantumCheck.pyz schedule bundle.json`. |

The ZIP includes the source and a portable Python application. Extract the ZIP and use Python 3.11 or newer. In that folder, `python3 -m quantumcheck` and `python3 QuantumCheck.pyz` accept the same commands. On Windows, substitute `py` for `python3`. A source-only checkout needs the AWS dependency for a live check. Install it in an isolated environment with `python3 -m pip install '.[aws]'`. Offline exercises work without that extra.

## What to do with the first result

- **Mixed results or standard only** · Check the job and the destination before updating anything. Ask whether the client supports hybrid post-quantum connections and whether a proxy sits between the job and S3. Make a test transfer with dummy data after a change, then check the new evidence. Do not interrupt backups.
- **No match or unclear** · Check the expected time, the storage location, the trail's scope and delivery, and read permissions. Confirm whether that application actually moves files to or from S3. Check pricing with IT before enabling more logging. An absent record alone does not establish a failure.
- **Extra on all samples** · Every request matched to this application showed the added protection. One request is enough to appear here. Check whether the sample includes all the jobs you care about. If every app has mixed results, this count will be zero even when some requests used the added protection.
- **Check delivery** · A failed attempt to finish an upload is separate from the protection used for its parts. Ask IT to verify the intended file arrived. Multiple attempts can refer to the same file. The report names the sender only when the record supports a reliable match or matches your application map.

In the JSON output, the sum of each application's `failed_completions` and the `unmatched_failures` count equals the overall `failed_completions` count. Attempts to finish uploads never increase the transfer total. The message under `delivery` uses the same masked names as the rest of a masked report.

The lifetime selector changes the urgency advice locally. It does not change the AWS counts or predict when future computers will be available.

## Sign in and control scope

Use a trusted profile on a trusted machine. Use your existing AWS sign-in, never paste access keys into QuantumCheck or the pilot website. For [AWS CLI browser login](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html) use a current AWS CLI v2. Example refresh commands for two different sign-in methods follow. Use only the one that matches your organization.

```sh
aws login --profile quantumcheck-console
aws sso login --profile NAME
```

An explicitly selected profile or credentials in the shell take precedence over automatic discovery. For ordinary direct profiles, Community can verify up to eight candidates using AWS identity calls. Only the selected account is used to read resources. Ambiguous sessions require a choice or an explicit profile. Pass `--profile NAME` if you want to skip discovery. A login check may refresh a local session. A configured credential helper may run for an explicitly selected or environment profile. Do not use untrusted profile files.

```sh
python3 QuantumCheck.pyz aws --login-only
python3 QuantumCheck.pyz aws --profile NAME --expect-account 123456789012 --region us-east-2
python3 QuantumCheck.pyz aws --days 1 --max-files 60 --retention 10+ --redact
```

Replace the example account number with the intended one before use. A mismatch stops resource reads. Repeat `--region` to check several regions. Without this flag, the check requests enabled regions and discloses any fallback to the sign-in region. A missing region for a browser profile defaults to us-east-1 for sign-in. One standard commercial AWS account per run.

## Read permissions and costs

Ask IT to approve the scope. Start with a dedicated read-only role or profile and existing audit logs. There is no requirement to grant administrator access. Review the [allowed operations](../quantumcheck/aws_common.py) and apply your own region and resource restrictions.

| Purpose | Operations or permissions |
| --- | --- |
| Confirm identity and enabled regions | STS GetCallerIdentity and `ec2:DescribeRegions` |
| List storage locations | `s3:ListAllMyBuckets` |
| Check trail configuration and current logging | `cloudtrail:DescribeTrails`, `cloudtrail:GetTrailStatus`, `cloudtrail:GetEventSelectors` |
| List and read CloudTrail deliveries | `s3:ListBucket` restricted by trail prefix and `s3:GetObject` on the specific trail objects. Reading SSE-KMS encrypted logs may require `kms:Decrypt` on their log key through S3. |
| Find likely workloads | `lambda:ListFunctions`, `ec2:DescribeInstances` and `iam:GetInstanceProfile` |

Do not grant broad access to customer file contents. The reader requests matching CloudTrail delivery files only. For a direct trail this is the configured prefix, if present, followed by `AWSLogs/ACCOUNT/CloudTrail/REGION/YYYY/MM/DD/`. The reader checks expected bucket ownership. Centralized, organization and unsupported trail layouts may need a separate scoped export. A denial can leave part of the result unknown.

Calls, object retrieval and key usage may cost money. Community never enables logging. File-level data events may not be configured, even if other AWS activity appears in event history. Review [AWS data event guidance](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/logging-data-events-with-cloudtrail.html) and [cost assumptions](COSTS.md) with IT.

## How evidence is counted

By default the review samples up to 120 eligible files over seven days. Choose 1, 7 or 30 days and a file cap from 1 to 120. The review also limits listing, file sizes and workload discovery. The coverage notes record gaps, unsupported scopes and failed reads. Results depend on trail delivery time, event time and permissions. The scan does not verify CloudTrail digests.

Only file-carrying `PutObject`, `UploadPart` and `GetObject` requests without a recorded error are counted. Control operations such as starting and completing multipart uploads are separate. Failed completions call for a retry check. Exact duplicate events are removed. Conflicting or missing identifiers cannot be used to confirm protection.

[Amazon S3 documents the key exchange field](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingEncryptionInTransit.PQ-TLS.html). The two recognized hybrid groups require TLS 1.3. The three recognized traditional groups are counted separately. Unsupported events, missing detail or ambiguous fields cannot establish hybrid use. Counts describe the observed connection ending at S3. They cannot establish what happened before a proxy, confirm the contents of an upload, check encryption at rest or establish whether anyone accessed your data.

Current Lambda functions and EC2 instances can suggest which workload made a request. A name or role alone is not proof of a business application. Confirm matches with the provider. An entry can represent a server, function or owner-supplied job. A single server can run several jobs. Unmatched requests remain visible outside the application counts. An entry with any standard-only request needs review. Remaining entries with unknown or no requests are unverified. Only the remaining all-hybrid entries qualify for the extra-protection group. These three groups do not overlap.

## Optional application names

If a role or user is dedicated to one job, save a local UTF-8 CSV with this exact header and replace the fictional example. Use `normal` or `high` for priority. A blank bucket matches that principal across buckets. Do not map a shared role as a dedicated application. Owner labels are assumptions, never proof of attribution.

```csv
application,owner,priority,principal,bucket
Payroll backup,IT provider,high,arn:aws:iam::123456789012:role/ExampleDedicatedRole,example-payroll
```

```sh
python3 QuantumCheck.pyz aws --app-map my-apps.csv
```

## Private output

The terminal lists all application entries. The standard command creates one local HTML report. Use `--no-html` for terminal output only, `--out new-file.html` to choose an unused name, or `--format json` for structured output on stdout. JSON does not create HTML unless paired with `--out`. Keep terminal captures and JSON as private as the report. Never post real files in an issue. Rerun with `--redact` to mask account, workload and storage labels, owner names and exact per-route times. Dates, counts and regions may still identify an environment.

A completed AWS review returns exit code 0 even when evidence is missing. Inspect `status` in JSON for `action`, `unknown`, `partial` or `observed`. A setup or output failure returns 2. The separate schedule command returns 1 on a real HOLD. Its fictional walkthrough returns 0 when the demonstration runs successfully.

## When the Advanced Pilot helps

Community shows every finding it produces. The optional [Advanced Pilot](https://quantumcheck.regulateaiml.com) compares provider answers with AWS observations, adds a detailed application and cryptographic inventory and prepares a consolidated IT message. It cannot reconstruct absent records. Download it into a different folder because the two launchers share a filename. Nothing is submitted by Community.
