# QuantumCheck 1.4.2 pilot guide

Pick one recent backup that matters to your business. Note when it ran, where it went and what your provider told you about it. Those details help you check that you’re looking at the right transfer.

[Open the fictional business report](https://cloudpayload.github.io/QuantumCheck/report.html) · [Join the QuantumCheck Pilot](https://quantumcheck.regulateaiml.com)

## Try it offline

The pilot is a separate download from the [open-source review](../README.md#open-source-documentation). No Python installation is needed.

1. On the [Pilot page](https://quantumcheck.regulateaiml.com), request a code by email. Enter the six-digit code in the same browser.
2. Choose your operating system, review and accept the evaluation terms, then download the app to a private folder. Keep the page open for activation.
3. Open a terminal or PowerShell in that folder and run the commands for your computer.

**Mac or Linux** · Terminal

```sh
chmod +x ./QuantumCheck
./QuantumCheck business --demo
```

**Windows** · PowerShell

```powershell
.\QuantumCheck.exe business --demo
```

At the first activation prompt, select **Copy activation code** on the download page. Paste this private code into the prompt and press Enter. It stays hidden as you paste. The six-digit email code is only for the website.

This example uses fictional data and makes no AWS calls. Open the HTML report. The provider says it enabled post-quantum protection for **Payroll Backup**. Both sampled requests were encrypted, but only one used that extra protection. The sample alone can’t tell you which method the job uses today.

## Check one AWS account

Get permission to review the account, then sign in to AWS locally. The review reads settings and samples existing logs. It makes no changes to your AWS resources. AWS may charge for requests, retrieval and key use.

- **Mac or Linux** `./QuantumCheck business`
- **Windows PowerShell** `.\QuantumCheck.exe business`

1. Choose the intended account if prompted. To specify a profile, add `--profile NAME`.
2. Answer the optional questions about your services. Identify sensitive files, how long they must stay private and what the provider confirmed. Link a service to a listed application only if you recognize the match.
3. Open the private HTML report. Start with the priorities on page one. Select **Read or select the message** to review it, then **Copy message** to paste it into your own email. QuantumCheck sends nothing.
4. Open **Details for your IT provider** to see the action plan, the application and cryptographic inventory and the records behind each finding.

> **A useful follow-up for the payroll example**
>
> Which payroll job did you check, and when? Could you explain why the two requests used different protection, then test the same job with dummy data and show us the result?

## Export the inventory

The report already includes the inventory. To save a separate spreadsheet as well, choose a new filename.

- **Mac or Linux** `./QuantumCheck business --inventory-csv inventory.csv`
- **Windows PowerShell** `.\QuantumCheck.exe business --inventory-csv inventory.csv`

Use the application reference to find related transfer records in the same review. Entries can include services you listed and workloads detected in AWS. The total is not a count of distinct installed programs.

For more detail, add `--storage-details` to read selected S3 bucket encryption defaults or `--key-details` to read selected AWS KMS key metadata. These options may require extra permissions and incur charges. A bucket default alone cannot establish which key protected a particular file.

## Give the job a familiar name

For an AWS-only review, use `./QuantumCheck aws` on Mac or Linux, or `.\QuantumCheck.exe aws` in Windows PowerShell. If your provider confirms a dedicated role for a job, save this example as `my-apps.csv` and replace the fictional role and bucket. Keep the file private.

```csv
application,owner,priority,principal,bucket
Payroll backup,IT provider,high,arn:aws:iam::000000000000:role/BackupAgent,example-nightly-backups
```

- **Mac or Linux** `./QuantumCheck aws --app-map my-apps.csv`
- **Windows PowerShell** `.\QuantumCheck.exe aws --app-map my-apps.csv`

## Check the limits before sharing

By default, QuantumCheck samples up to 120 eligible CloudTrail log files from seven days in one account. Missing records, permissions and shared roles can leave a transfer unverified. A setting that supports post-quantum protection doesn’t prove a particular connection used it. For a list of expected uploads, use the [separate schedule review](PILOT.md).

Keep the private report, application map and CSV internal. Review the masked `-Share.html` copy before sharing. It retains dates, regions, business categories and findings. No credentials or logs belong on the pilot signup page or in public issues.

[QuantumCheck home](https://cloudpayload.github.io/QuantumCheck/) · [Open-source project](../README.md) · [Share feedback using fictional examples](https://github.com/cloudpayload/QuantumCheck/issues/new?template=pilot-feedback.md)
