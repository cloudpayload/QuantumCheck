# Did last night’s payroll backup use post-quantum protection?

Pick one backup that matters to your business. Write down when it ran and which Amazon S3 bucket received it. You’ll use those details to check whether the report covers the right transfer.

[View a fictional report](https://cloudpayload.github.io/QuantumCheck/report.html) · [Join the QuantumCheck Pilot](https://quantumcheck-pilot.ss2usa.chatgpt.site/)

The AWS pilot uses a separate **QuantumCheck 1.3.0** download. Verify your email to get the file. Your code may take a little time to arrive.

## Try it offline

Save `QuantumCheck.pyz` in a private folder. Open a terminal in that folder and use Python 3.11 or newer.

```sh
python3 QuantumCheck.pyz aws --demo
```

Open the private HTML report and find `payroll-backup`. Both fictional transfers were encrypted. Only one used hybrid post-quantum key exchange. Before upgrading, check whether the backup software or its settings changed between runs.

## Check one AWS account

Get permission to read application settings and audit logs. Sign in locally to the intended AWS account. This command makes read-only requests. AWS may charge for requests, data retrieval and key use.

```sh
python3 QuantumCheck.pyz aws
```

Choose the correct profile if prompted. In the private report, start with **Which applications need attention?** Compare the bucket and time with your notes, then check the coverage notices.

By default, QuantumCheck samples up to 120 CloudTrail files from seven days. It uses AWS roles and session details to match S3 transfers to likely Lambda functions or EC2 servers. Shared roles can leave the sender uncertain.

The report also checks selected load balancer, CloudFront and API Gateway settings. A setting alone can’t tell you what your backup used. If the sample misses your backup, its protection remains unknown.

## Give the job a familiar name

If your provider confirms a dedicated role, save this example as `my-apps.csv` and replace the fictional role and bucket. Keep the file private.

```csv
application,owner,priority,principal,bucket
Payroll backup,IT provider,high,arn:aws:iam::000000000000:role/BackupAgent,example-nightly-backups
```

```sh
python3 QuantumCheck.pyz aws --app-map my-apps.csv
```

## Ask your provider

> Can you match last night’s payroll backup to its S3 records, show which connections used hybrid protection and tell me what you’d change and retest?

Reports stay on your computer. Review the masked `-Share.html` copy before sharing. Dates, regions and findings may still identify your business.

[QuantumCheck home](https://cloudpayload.github.io/QuantumCheck/) · [Open-source project](../README.md)
