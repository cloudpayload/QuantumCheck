# Validation against a real AWS account

This procedure tests the method on two uploads in an isolated sandbox. Allow time for log delivery and validation. It uses the unmodified AWS CLI as the upload client, so levels 1 and 2 are tested with an ordinary upload client.

The [first live pilot](VALIDATION_RECORD.md) used a private wrapper around QuantumCheck 0.4.1 and AWS CLI 2.44.0. It exercised the two upload types below. The maintainer did not run this manual walkthrough verbatim. Before repeating it, check the commands against your environment and record any failures as well as successes.

For a quick offline exercise, run `python3 -m examples.pilot_replay` from the repository root. The replay generates fictional data. It cannot verify a real TLS connection or validate CloudTrail digests.

## Before you start

- Use an AWS account you are authorized to test in. Use synthetic files only. Do not run this against a production bucket or trail.
- You need the AWS CLI version 2, Python 3.10 or newer, and this package installed (`python3 -m pip install .`).
- You need one S3 general purpose bucket for the test objects and one CloudTrail trail that logs data events for it.

### The trail

Create a trail for this test, with [log file validation](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html) turned on, delivering to a second bucket. The CloudTrail console sets the delivery bucket's policy for you. Then select data events for the test prefix only, using [advanced event selectors](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/filtering-data-events.html):

```json
[
  {
    "Name": "QuantumCheck validation",
    "FieldSelectors": [
      { "Field": "eventCategory", "Equals": ["Data"] },
      { "Field": "resources.type", "Equals": ["AWS::S3::Object"] },
      { "Field": "resources.ARN", "StartsWith": ["arn:aws:s3:::YOUR-TEST-BUCKET/pqc-validation/"] }
    ]
  }
]
```

Use the console on a new, dedicated test trail. Never replace the selectors of an existing shared trail. Check delivery before starting the exercise.

Data events are charged from the first event. The number depends on part size, client retries and other selected activity. See [COSTS.md](COSTS.md).

## 1. Record the client

```sh
aws --version
python3 --version
aws sts get-caller-identity --query Arn --output text
```

Write down all three answers. The key exchange a client negotiates depends on its build, so the client version is part of the result.

## 2. Set the names

```sh
export AWS_REGION=us-east-1
export ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
export DATA_BUCKET=YOUR-TEST-BUCKET
export TRAIL_BUCKET=YOUR-TRAIL-BUCKET
export TRAIL_ARN=arn:aws:cloudtrail:$AWS_REGION:$ACCOUNT:trail/YOUR-TRAIL
umask 077
export ROOT="$PWD"
export RUN_ID=$(python3 -c 'import uuid; print(uuid.uuid4().hex)')
export PREFIX="pqc-validation/$RUN_ID"
mkdir -p "work/$RUN_ID/objects" "work/$RUN_ID/logs" && cd "work/$RUN_ID"
printf 'Test prefix %s\n' "$PREFIX"
```

## 3. Upload

```sh
head -c 268435456 /dev/urandom > multipart.bin   # 256 MiB, above the CLI's multipart threshold
head -c 1048576 /dev/urandom > single.bin        # 1 MiB, one PutObject

date -u +%Y-%m-%dT%H:%M:%SZ                      # write this down as START
aws s3 cp multipart.bin s3://$DATA_BUCKET/$PREFIX/multipart.bin
aws s3 cp single.bin s3://$DATA_BUCKET/$PREFIX/single.bin
sleep 60
date -u +%Y-%m-%dT%H:%M:%SZ                      # write this down as END
```

## 4. Ask S3 about the objects

```sh
aws s3api get-object-attributes --bucket $DATA_BUCKET --key $PREFIX/multipart.bin \
    --object-attributes ETag ObjectParts ObjectSize > objects/multipart.json
aws s3api get-object-attributes --bucket $DATA_BUCKET --key $PREFIX/single.bin \
    --object-attributes ETag ObjectParts ObjectSize > objects/single.json
```

Open both files. The first should hold `ObjectParts.TotalPartsCount` and an ETag that ends in a hyphen and the same number. The second should have an ETag without a multipart suffix and normally no multipart count. Record any differences. Both should hold `LastModified` between START and END. This checks assumptions A2 and A3 in [METHOD.md](METHOD.md).

These two calls are reads. Check whether your trail included them. They do not contribute to the upload totals.

## 5. Write the schedule

Save this as `plan.json`, with your own values. Replace `YOUR-RUN-ID` with the generated identifier. For `principal`, use the ARN from step 1 if you are an IAM user. If you are using a role, use the role's ARN in the form `arn:aws:iam::ACCOUNT:role/NAME`.

```json
[
  {
    "run": "multipart",
    "bucket": "YOUR-TEST-BUCKET",
    "key": "pqc-validation/YOUR-RUN-ID/multipart.bin",
    "account": "YOUR-ACCOUNT-ID",
    "region": "us-east-1",
    "principal": "ARN-OF-THE-UPLOADER",
    "start": "START",
    "end": "END"
  },
  {
    "run": "single",
    "bucket": "YOUR-TEST-BUCKET",
    "key": "pqc-validation/YOUR-RUN-ID/single.bin",
    "account": "YOUR-ACCOUNT-ID",
    "region": "us-east-1",
    "principal": "ARN-OF-THE-UPLOADER",
    "start": "START",
    "end": "END"
  }
]
```

In a real review, the job owner saves the schedule before the run. Here you record it afterwards to test the mechanics. Do not treat this exercise as independent evidence of coverage.

## 6. Wait, then fetch and validate the logs

[CloudTrail typically delivers logs within about five minutes of a call, and does not guarantee that time](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/get-and-view-cloudtrail-log-files.html). Wait at least 15 minutes after END.

```sh
aws s3 sync s3://$TRAIL_BUCKET/AWSLogs/$ACCOUNT/CloudTrail/$AWS_REGION/$(date -u +%Y/%m/%d)/ logs/
```

If your trail uses a prefix or belongs to an organization, the path differs. If the test ran close to midnight UTC, fetch both days.

Digest files arrive about once an hour. When the hour has passed, [validate the delivered files in place](https://docs.aws.amazon.com/cli/latest/reference/cloudtrail/validate-logs.html):

```sh
aws cloudtrail validate-logs --trail-arn $TRAIL_ARN --start-time START
```

Validation shows that delivered files were not changed afterwards. It does not show that the trail selected every event.

## 7. State the confirmations

Save this as `scope.json`. Set each value to `true` only if it is true.

```json
{
  "direct": false,
  "same_scope": false,
  "separate_custody": false,
  "settled": false,
  "export_reviewed": false
}
```

In a solo test you hold the schedule, the trail and the object, so `separate_custody` is false. **Level 2 will then return HOLD with "custody unconfirmed", and that is the correct answer.** All technical checks still run. Keep the actual custody result and inspect the `jobs` entries.

## 8. Collect, inspect and review

```sh
quantumcheck collect --plan plan.json --logs logs --objects objects --scope scope.json --out bundle.json
quantumcheck inspect bundle.json
quantumcheck review bundle.json --level 1
quantumcheck review bundle.json --level 2
```

From `inspect`, record:

- the operations and their counts. Expect one `CreateMultipartUpload`, one `CompleteMultipartUpload`, as many `UploadPart` events as S3 reported parts, and one `PutObject`
- the key exchange values
- whether every `UploadPart` event has `partNumber` and `uploadId` (assumption A1)
- whether every event has `tlsDetails` (assumption A5)
- the user agent, which should name the client from step 1

Record the decision and the reasons at both levels.

## 9. Two negative controls

Use fictional modifications to a copy and inspect the added reasons, even if the baseline is already HOLD. Skip a control if its required events are absent.

**A missing record.** Remove one part's record from a copy of the bundle. Never edit the source files.

```sh
python3 - <<'EOF'
import json
bundle = json.load(open("bundle.json"))
event = next(e for e in bundle["logs"] if e.get("eventName") == "UploadPart")
bundle["synthetic"] = True
original = bundle["logs"]
bundle["logs"] = [e for e in original if e["eventID"] != event["eventID"]]
with open("control_missing.json", "x") as f:
    json.dump(bundle, f)
bundle["logs"] = original
for e in original:
    if e["eventID"] == event["eventID"]:
        e["tlsDetails"] = {"tlsVersion": "TLSv1.3", "keyExchange": "x25519"}
with open("control_classical.json", "x") as f:
    json.dump(bundle, f)
EOF
quantumcheck review control_missing.json --level 1
quantumcheck review control_missing.json --level 2
quantumcheck review control_classical.json --level 1
```

For an otherwise clean upload, the first control retains hybrid observations at level 1 and adds `part event missing` at level 2. The second control simulates a classical observation. Expect `classical observed` for a direct IAM caller. Neither control is evidence about a real client's behavior.

## 10. Optional: level 3

Level 3 needs receipts, so it needs a client that records them. The reference client uses boto3.

```sh
python3 -m pip install boto3
python3 -c "import ssl; print(ssl.OPENSSL_VERSION)"
date -u +%Y-%m-%dT%H:%M:%SZ                      # START for this run
python3 "$ROOT/examples/level3_upload.py" multipart.bin $DATA_BUCKET $PREFIX/level3.bin \
    --run level3 --receipts receipts.json
sleep 60
date -u +%Y-%m-%dT%H:%M:%SZ                      # END for this run
```

Add a `level3` run to `plan.json`, save its object attributes as `objects/level3.json`, fetch the logs again after the wait, then:

```sh
quantumcheck collect --plan plan.json --logs logs --objects objects --scope scope.json \
    --receipts receipts.json --out bundle3.json
quantumcheck review bundle3.json --level 3
```

The runs that used the AWS CLI have no receipts, so level 3 holds them. That is correct. Read the `level3` run's entry under `jobs`. For a missing event, investigate export completeness and delivery before attributing a discrepancy to the request ID.

A level 3 result describes the client that produced the receipts. boto3 and the AWS CLI can link different TLS libraries, so this run says nothing about the key exchange your production client negotiates.

## 11. Clean up

List the objects under this run's exact prefix before cleanup.

```sh
aws s3 ls "s3://$DATA_BUCKET/$PREFIX/"
```

Verify the account, bucket, prefix and versions. Remove only the synthetic objects you created for this run, using the console. Check for incomplete multipart uploads from this test. Follow your sandbox retention policy for logs and for retiring a dedicated test trail. Never disable shared logging.

Keep `bundle.json`, the downloaded logs and your notes in a private place. They hold your account ID, object names and request IDs. Do not attach them to an issue.

## 12. Write it down

Fill in [VALIDATION_RECORD.md](VALIDATION_RECORD.md). If you are not the maintainer, a [field report](../.github/ISSUE_TEMPLATE/field-report.md) with counts and decisions, and no identifiers, helps everyone who uses this tool. Report results that count against the method as readily as the ones that support it.
