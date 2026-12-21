# Estimated operating costs

You can run all 28 synthetic cases locally at no AWS cost. For a real review, check which S3 data events your organization already records. Budget separately for logging, storage, requests and staff time.

| Item | Who pays | Size |
|---|---|---|
| CloudTrail data events for the upload destination | Whoever owns the trail | Event charges estimated below |
| Storage of the delivered log files, and one `GetObjectAttributes` call per object reviewed | Whoever owns the trail bucket and runs the review | Measure storage, retrieval and request charges for the selected workflow |
| Reviewer time | Your IT team or research group | **Unmeasured.** Track setup and review time separately in a [pilot](PILOT.md) |

These are estimates. Check current prices for your Region before planning a trial.

## The CloudTrail charge

[AWS charges $0.10 per 100,000 data events delivered to Amazon S3](https://aws.amazon.com/cloudtrail/pricing/). This estimate assumes one delivered data event per request and one copy of the trail.

    monthly charge = requests per upload × uploads per month ÷ 100,000 × $0.10

An upload below the client's multipart threshold is one request. A larger one is a start request, one request per part and a completion request. With the AWS CLI's defaults, [the threshold and the part size are both 8 MiB](https://docs.aws.amazon.com/cli/latest/topic/s3-config.html). S3 allows at most 10,000 parts, so a client must use larger parts for a very large upload. This estimate assumes the part size doubles until the upload fits.

The table assumes 30 uploads per month.

| Archive size | Parts | Requests per upload | Events per month | CloudTrail charge per month |
|---|---:|---:|---:|---:|
| 100 MiB | 13 | 15 | 450 | $0.00045 |
| 1 GiB | 128 | 130 | 3,900 | $0.00390 |
| 10 GiB | 1,280 | 1,282 | 38,460 | $0.03846 |
| 100 GiB | 6,400 | 6,402 | 192,060 | $0.19206 |
| 1 TiB | 8,192 | 8,194 | 245,820 | $0.24582 |

For one 10 GiB archive each night, this works out to roughly four cents a month in data event fees. At the same size and frequency, 50 independent jobs would cost about $1.92 and 500 about $19.23. These figures exclude storage, other requests and staff time.

From the repository root, adjust the inputs for your job.

```sh
python3 -m quantumcheck cost --size-gib 10 --runs 30
python3 -m quantumcheck cost --size-gib 250 --runs 4 --part-mib 64 --threshold-mib 64
python3 -m quantumcheck cost --size-gib 10 --usd-per-100k 0.10 --other-events 5
```

## What moves the number

- **The selector decides the bill.** CloudTrail charges for every event the trail's selectors match. A selector on a whole busy bucket logs every read and write in it. Limit the selector to the backup prefix, as in [AWS_VALIDATION.md](AWS_VALIDATION.md). Level 2 needs writes only, so `readOnly` set to `false` in the selector cuts reads out. You then lose the report's line about downloads.
- **Part size.** The estimate uses the AWS CLI's defaults. Other clients choose other part sizes, and so can the CLI in its other transfer modes. A larger part size means fewer events. In [one public report](https://github.com/sophieships/fermplot/issues/286#issuecomment-7435942290) a 259.1 MiB upload produced 32 part requests where this model predicts 33.
- **Retries and repeated runs** add events.
- **A second copy of the events.** Sending the same events to CloudWatch Logs, CloudTrail Lake or a second trail is charged separately. This tool needs none of them.

## Measuring what you cannot estimate

`quantumcheck collect` prints the number of log files, their total size and the average stored bytes per record. Multiply the bytes by your storage price and retention period for the log storage cost. The [first AWS pilot](VALIDATION_RECORD.md) did not measure average stored bytes per record. Dividing a compressed evidence archive by 35 would also count digests, reports and other files.

For the sandbox exercise, count the events actually delivered and apply your rate. For a field study, report the time it took to obtain access, prepare the evidence and review the findings separately. The project has no measured savings to report.
