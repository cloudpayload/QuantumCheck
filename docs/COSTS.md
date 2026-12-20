# Estimated operating costs

The tool is free, runs offline and needs no AWS service of its own. Three things cost money or time when you use it.

| Item | Who pays | Size |
|---|---|---|
| CloudTrail data events for the upload destination | Whoever owns the trail | Event charges estimated below |
| Storage of the delivered log files, and one `GetObjectAttributes` call per object reviewed | Whoever owns the trail bucket and runs the review | Small. Measure it as shown below |
| Reviewer time | The provider | **Unknown.** Nobody has measured it. [PILOT.md](PILOT.md) is designed to |

These are estimates. Check current prices before you quote them to a customer.

## The CloudTrail charge

[AWS charges $0.10 per 100,000 data events delivered to Amazon S3](https://aws.amazon.com/cloudtrail/pricing/). Data events have no free tier. Every request to the selected destination is one event.

    monthly charge = requests per upload × uploads per month ÷ 100,000 × $0.10

An upload below the client's multipart threshold is one request. A larger one is a start request, one request per part and a completion request. With the AWS CLI's defaults, [the threshold and the part size are both 8 MiB](https://docs.aws.amazon.com/cli/latest/topic/s3-config.html). S3 allows at most 10,000 parts, so a client must use larger parts for a very large upload. This estimate assumes the part size doubles until the upload fits.

One upload every night, 30 a month:

| Archive size | Parts | Requests per upload | Events per month | CloudTrail charge per month |
|---|---:|---:|---:|---:|
| 100 MiB | 13 | 15 | 450 | $0.00045 |
| 1 GiB | 128 | 130 | 3,900 | $0.00390 |
| 10 GiB | 1,280 | 1,282 | 38,460 | $0.03846 |
| 100 GiB | 6,400 | 6,402 | 192,060 | $0.19206 |
| 1 TiB | 8,192 | 8,194 | 245,820 | $0.24582 |

A provider with 50 customers who each upload 10 GiB a night would log about 1.9 million events a month, or about $1.92. With 500 such customers it is about $19.23.

Recompute for your own case:

```sh
quantumcheck cost --size-gib 10 --runs 30
quantumcheck cost --size-gib 250 --runs 4 --part-mib 64 --threshold-mib 64
quantumcheck cost --size-gib 10 --usd-per-100k 0.10 --other-events 5
```

## What moves the number

- **The selector decides the bill.** CloudTrail charges for every event the trail's selectors match. A selector on a whole busy bucket logs every read and write in it. Limit the selector to the backup prefix, as in [AWS_VALIDATION.md](AWS_VALIDATION.md). Level 2 needs writes only, so `readOnly` set to `false` in the selector cuts reads out. You then lose the report's line about downloads.
- **Part size.** The estimate uses the AWS CLI's defaults. Other clients choose other part sizes, and so can the CLI in its other transfer modes. A larger part size means fewer events. In [one public report](https://github.com/sophieships/fermplot/issues/286#issuecomment-7435942290) a 259.1 MiB upload produced 32 part requests where this model predicts 33.
- **Retries and repeated runs** add events.
- **A second copy of the events.** Sending the same events to CloudWatch Logs, CloudTrail Lake or a second trail is charged separately. This tool needs none of them.

## Measuring what you cannot estimate

`quantumcheck collect` prints the number of log files, their total size and the average stored bytes per record. Multiply the bytes by your storage price and retention period for the log storage cost. For this project the figure is unmeasured, because no live run has been recorded.

The validation procedure produces fewer than 100 data events, which is well under one US cent at the rate above.

## What is not here

No figure for reviewer minutes per customer, and no claim of savings. Both need a pilot. A provider that already logs S3 data events for other reasons adds no CloudTrail charge by using this tool.
