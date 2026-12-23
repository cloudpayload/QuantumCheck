"""Fictional responses. Run the same assessment code without credentials or network access."""
import gzip
import io
import json
from datetime import timedelta

ACCOUNT = "000000000000"
REGION = "us-east-1"


class DemoSession:
    region_name = REGION

    def __init__(self, now):
        self.now = now
        folder = f"AWSLogs/{ACCOUNT}/CloudTrail/{REGION}/{now:%Y/%m/%d}/"
        self.key = folder + f"{ACCOUNT}_CloudTrail_{REGION}_{now:%Y%m%dT%H%MZ}_abcdefgh12345678.json.gz"
        events = []
        for index, (bucket, method) in enumerate((
                ("example-payroll", "x25519"), ("example-payroll", "X25519MLKEM768"),
                ("example-photos", "X25519MLKEM768"))):
            role = "PayrollRole" if index < 2 else "PhotoRole"
            sender = "payroll-backup" if index < 2 else "i-0123456789abcdef0"
            identity = {"type": "AssumedRole", "accountId": ACCOUNT,
                        "arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/{role}/{sender}",
                        "sessionContext": {"sessionIssuer": {"type": "Role",
                                           "arn": f"arn:aws:iam::{ACCOUNT}:role/{role}"}}}
            events.append(dict(eventSource="s3.amazonaws.com", eventCategory="Data",
                               eventType="AwsApiCall", eventName="PutObject",
                               eventTime=(now - timedelta(minutes=15 * (2 - index))).strftime("%Y-%m-%dT%H:%M:%SZ"),
                               eventID=f"sample-{index}", recipientAccountId=ACCOUNT, awsRegion=REGION,
                               userIdentity=identity, userAgent=("Boto3/1.39.2", "Boto3/1.42.0",
                                                              "aws-cli/2.34.53")[index],
                               requestParameters={"bucketName": bucket, "key": "example"},
                               tlsDetails={"tlsVersion": "TLSv1.3", "keyExchange": method,
                                           "cipherSuite": "TLS_AES_128_GCM_SHA256"}))
        self.body = gzip.compress(json.dumps({"Records": events}).encode())

    def client(self, service, *, region_name):
        return self

    def get_caller_identity(self):
        return {"Account": ACCOUNT, "Arn": f"arn:aws:iam::{ACCOUNT}:user/example"}

    def describe_regions(self, **kwargs):
        return {"Regions": [{"RegionName": REGION}]}

    def list_functions(self, **kwargs):
        return {"Functions": [{"FunctionName": name, "Role": f"arn:aws:iam::{ACCOUNT}:role/{role}"}
                              for name, role in (("payroll-backup", "PayrollRole"),
                                                 ("invoice-export", "InvoiceRole"))]}

    def describe_instances(self, **kwargs):
        profile = f"arn:aws:iam::{ACCOUNT}:instance-profile/PhotoProfile"
        server = {"InstanceId": "i-0123456789abcdef0", "IamInstanceProfile": {"Arn": profile},
                  "Tags": [{"Key": "Name", "Value": "Photo archive"}]}
        return {"Reservations": [{"Instances": [server]}]}

    def get_instance_profile(self, **kwargs):
        profile = f"arn:aws:iam::{ACCOUNT}:instance-profile/PhotoProfile"
        return {"InstanceProfile": {"Arn": profile, "Roles": [{"Arn": f"arn:aws:iam::{ACCOUNT}:role/PhotoRole"}]}}

    def list_buckets(self, **kwargs):
        return {"Buckets": [{"Name": "example-" + name, "BucketRegion": REGION}
                            for name in ("payroll", "invoices", "photos")]}

    def describe_trails(self, **kwargs):
        return {"trailList": [dict(TrailARN=f"arn:aws:cloudtrail:{REGION}:{ACCOUNT}:trail/example",
                                   HomeRegion=REGION, IsMultiRegionTrail=True, S3BucketName="example-trail-bucket",
                                   IsOrganizationTrail=False)]}

    def get_trail_status(self, **kwargs):
        return {"IsLogging": True}

    def get_event_selectors(self, **kwargs):
        return {"TrailARN": kwargs["TrailName"], "EventSelectors": [
            {"ReadWriteType": "All", "DataResources": [{"Type": "AWS::S3::Object",
             "Values": ["arn:aws:s3:::example-photos/", "arn:aws:s3:::example-payroll/"]}]}]}

    def list_objects_v2(self, **kwargs):
        obj = dict(Key=self.key, Size=len(self.body), ETag='"example"')
        return {"IsTruncated": False, "Contents": [obj] if self.key.startswith(kwargs["Prefix"]) else []}

    def get_object(self, **kwargs):
        return {"Body": io.BytesIO(self.body), "ContentLength": len(self.body)}
