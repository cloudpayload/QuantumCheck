"""Contract tests with local clients only. No credentials or live SDK calls."""
import gzip
import io
from importlib.util import find_spec
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from quantumcheck import aws_trails
from quantumcheck.aws_common import PageError
from quantumcheck.aws_trails import sample_logs


NOW = datetime(2026, 5, 10, 6, 0, tzinfo=timezone.utc)
ACCOUNT = "123456789012"
REGION = "us-west-1"
OTHER = "us-east-2"
TRAIL = dict(TrailARN=f"arn:aws:cloudtrail:{REGION}:{ACCOUNT}:trail/test",
             S3BucketName="example-trail-bucket", IsOrganizationTrail=False,
             HomeRegion=REGION, S3KeyPrefix="reports/audit")


def folder(region=REGION, when=NOW):
    return f"reports/audit/AWSLogs/{ACCOUNT}/CloudTrail/{region}/{when:%Y/%m/%d}/"


def key(region=REGION, when=NOW):
    return folder(region, when) + f"{ACCOUNT}_CloudTrail_{region}_{when:%Y%m%dT%H%MZ}_aB12cD34eF56gh78.json.gz"


def row(**fields):
    return dict(eventSource="s3.amazonaws.com", eventCategory="Data", recipientAccountId=ACCOUNT,
                awsRegion=REGION, eventTime="2026-05-10T06:00:00Z") | fields


def blob(*events):
    return gzip.compress(json.dumps({"Records": events}).encode())


class Fake:
    def __init__(self):
        self.trails = [TRAIL]
        self.objects = {key(): blob(row())}
        self.requests, self.gets, self.bodies = [], [], []

    def client(self, service, region_name):
        self.requests.append((service, region_name))
        return self

    def describe_trails(self, **kwargs):
        self.requests.append(kwargs)
        return {"trailList": self.trails}

    def list_objects_v2(self, **kwargs):
        self.requests.append(kwargs)
        return {"Contents": [{"Key": k, "Size": len(v), "ETag": '"abc"'}
                             for k, v in self.objects.items() if k.startswith(kwargs["Prefix"])],
                "IsTruncated": False}

    def get_object(self, **kwargs):
        self.requests.append(kwargs)
        self.gets.append(kwargs["Key"])
        data = self.objects[kwargs["Key"]]
        body = io.BytesIO(data)
        self.bodies.append(body)
        return {"ContentLength": len(data), "Body": body}


class Trails(unittest.TestCase):
    def setUp(self):
        self.aws = Fake()

    def run_sample(self, regions=(REGION,), **kwargs):
        return sample_logs(self.aws, ACCOUNT, regions, NOW, **kwargs)

    def test_owner_guard_prefix_conditions_and_deduplication(self):
        self.aws.trails.append(dict(TRAIL))
        events, issues, count = self.run_sample([REGION, REGION])
        self.assertEqual((events, issues, count), ([row()], [], 1))
        self.assertEqual(self.aws.gets, [key()])
        self.assertTrue(self.aws.bodies[0].closed)
        calls = [c for c in self.aws.requests if isinstance(c, dict)]
        self.assertEqual(calls[0], {"includeShadowTrails": True})
        self.assertEqual(calls[1]["Prefix"], folder())
        self.assertEqual(calls[2]["Prefix"], folder(when=NOW - timedelta(days=1)))
        for call in calls[1:]:
            self.assertEqual(call["ExpectedBucketOwner"], ACCOUNT)
            self.assertEqual(call["Bucket"], TRAIL["S3BucketName"])
        self.assertEqual(calls[-1]["IfMatch"], '"abc"')

    def test_previous_tool_reads_of_its_log_folder_are_separated(self):
        access = row(eventName="GetObject", userAgent="Boto3/1.45.5 QuantumCheck/1.0.0",
                     requestParameters={"bucketName": TRAIL["S3BucketName"], "key": key()})
        business = dict(access, requestParameters={"bucketName": "photos", "key": key()})
        self.aws.objects = {key(): blob(access, business)}
        events, issues, count = self.run_sample()
        self.assertEqual((events, count), ([business], 1))
        self.assertIn("QuantumCheck", str(issues))

    def test_scope_and_event_time_versus_delivery_time(self):
        first = row(eventTime="2026-05-09T06:00:00Z")
        earlier = key(when=NOW - timedelta(hours=24))
        self.aws.objects[earlier] = blob(first)
        self.aws.objects[key()] = blob(
            row(eventTime="2026-05-09T05:59:59Z"), row(eventTime="2026-05-10T06:00:01Z"),
            row(eventCategory="Management"), row(eventSource="sts.amazonaws.com"),
            row(eventTime="not a date"), row(recipientAccountId="999999999999"),
            row(awsRegion=OTHER), row())
        events, issues, count = self.run_sample(days=1)
        self.assertEqual(events, [row(), first])
        self.assertEqual(count, 2)
        self.assertEqual(len(issues), 2)

    def test_reject_unsupported_trail_locations(self):
        self.aws.trails = [
            dict(TRAIL, S3KeyPrefix=prefix) for prefix in ["/etc", "foo/../bar", "x//y", "a%2fb",
                                                           "a/.", "x\\y", "\n", "../AWSLogs"]]
        self.aws.trails += [dict(TRAIL, IsOrganizationTrail=True),
                            dict(TRAIL, TrailARN=TRAIL["TrailARN"].replace(ACCOUNT, "999999999999")),
                            dict(TRAIL, S3BucketName="127.0.0.1"),
                            dict(TRAIL, S3BucketName="other-s3alias"), {}]
        events, issues, count = self.run_sample()
        self.assertEqual((events, count), ([], 0))
        self.assertTrue(issues)
        self.assertEqual(len(self.aws.requests), 2)  # no S3 client created

    def test_bad_names_or_bad_sizes_are_never_requested(self):
        names = ["business.csv", key() + "/../foo.json.gz", key().replace(ACCOUNT, "999999999999"),
                 key().replace("0600Z", "0666Z"), key().replace("0600Z", "0601Z"),
                 key().replace("aB12cD34eF56gh78", "short"), key(OTHER),
                 key().replace("_CloudTrail_", "_CloudTrail-Digest_")]
        values = [{"Key": k, "ETag": '"x"', "Size": 5} for k in names]
        values += [dict(Key=key(), Size=aws_trails.COMPRESSED + 1, ETag='"x"'), dict(Key=key(), Size=2)]
        self.aws.list_objects_v2 = lambda **kw: {"Contents": values}
        self.assertTrue(self.run_sample()[1])
        self.assertEqual(self.aws.gets, [])

    def test_recent_first_and_fair_across_regions(self):
        self.aws.objects[key(OTHER)] = blob(row(awsRegion=OTHER))
        self.aws.objects[key(when=NOW - timedelta(minutes=2))] = blob(row())
        self.aws.objects[key(when=NOW - timedelta(minutes=1))] = blob(row())
        events, issues, count = self.run_sample([REGION, OTHER], max_files=2)
        self.assertTrue(issues)
        self.assertEqual(count, 2)
        self.assertEqual(self.aws.gets, [key(), key(OTHER)])
        self.assertEqual([e["awsRegion"] for e in events], [REGION, OTHER])

    def test_failed_get_does_not_hide_success_and_never_echoes_error(self):
        earlier = key(when=NOW - timedelta(hours=1))
        self.aws.objects[earlier] = blob(row())
        get = self.aws.get_object

        def fail_one(**args):
            if args["Key"] == key():
                raise OSError("private object " + key())
            return get(**args)
        self.aws.get_object = fail_one
        events, issues, count = self.run_sample()
        self.assertEqual((events, count), ([row()], 1))
        self.assertTrue(issues)
        self.assertNotIn("private", str(issues))
        self.assertNotIn(ACCOUNT, str(issues))

    def test_pagination_and_global_listing_limit(self):
        def paginated(**kwargs):
            if kwargs.get("ContinuationToken"):
                return Fake.list_objects_v2(self.aws, **kwargs)
            return {"IsTruncated": True, "NextContinuationToken": "next"}
        self.aws.list_objects_v2 = paginated
        self.assertEqual(self.run_sample(), ([row()], [], 1))
        with patch.object(aws_trails, "MAX_LISTS", 2):
            self.assertTrue(self.run_sample()[1])

    def test_oversized_malformed_and_corrupt_files(self):
        for data in [gzip.compress(b'{"Records":[],"Records":[]}'), b"invalid", gzip.compress(b"[]")]:
            self.aws.objects[key()] = data
            events, issues, read = self.run_sample()
            self.assertEqual((events, read), ([], 0))
            self.assertTrue(issues)
            self.assertTrue(self.aws.bodies[-1].closed)
        self.aws.objects[key()] = blob(row(huge="a" * 10000))
        with patch.object(aws_trails, "TOTAL", 512):
            events, issues, read = self.run_sample()
            self.assertEqual((events, read), ([], 0))
            self.assertIn("limit", str(issues))

    def test_no_trails_or_inaccessible_client(self):
        self.aws.trails = []
        self.assertTrue(self.run_sample()[1])
        self.aws.trails = [TRAIL]
        for service in ("cloudtrail", "s3"):
            def client(name, region_name):
                if name == service:
                    raise PageError("access denied")
                return self.aws
            self.aws.client = client
            self.assertIn("access denied", str(self.run_sample()[1]))

    def test_invalid_scope_prevents_all_requests(self):
        for args in [("bad", [REGION], NOW), (ACCOUNT, ["../"], NOW),
                     (ACCOUNT, [REGION], NOW.replace(tzinfo=None))]:
            with self.assertRaises(ValueError):
                sample_logs(self.aws, *args)
        self.assertFalse(self.aws.requests)

    def test_seven_day_default_includes_older_events_and_skips_outside_window(self):
        pilot = NOW - timedelta(hours=48)
        previous = NOW - timedelta(days=7)
        self.aws.objects = {
            key(when=pilot): blob(row(eventTime=pilot.strftime("%Y-%m-%dT%H:%M:%SZ"))),
            key(when=previous): blob(row(eventTime="2026-05-03T06:00:00Z"),
                                     row(eventTime="2026-05-03T05:59:59Z")),
            key(when=previous - timedelta(minutes=1)): blob(row()),
        }
        stats = {"other": "kept"}
        events, issues, count = self.run_sample(stats=stats)
        self.assertEqual(issues, [])
        self.assertEqual(count, 2)
        self.assertEqual([e["eventTime"] for e in events], ["2026-05-08T06:00:00Z", "2026-05-03T06:00:00Z"])
        self.assertEqual(stats["days_sampled"], 2)
        self.assertEqual((stats["files_listed"], stats["events"], stats["lists"]), (2, 2, 8))
        self.assertFalse(stats["limit_reached"])
        self.assertEqual(stats["other"], "kept")
        self.assertNotIn(ACCOUNT, str(stats))
        self.assertEqual(self.run_sample(days=1, stats=stats)[2], 0)
        self.assertEqual((stats["days_sampled"], stats["events"], stats["files_listed"]), (0, 0, 0))

    def test_30_day_window_handles_month_boundary_and_shares_space_with_older_days(self):
        # Ten busy hours per day would fill a newest-only sample within three days.
        self.aws.objects = {}
        for day in range(30):
            for hour in range(10):
                delivery = NOW - timedelta(days=day, hours=hour)
                stamp = delivery.strftime("%Y-%m-%dT%H:%M:%SZ")
                self.aws.objects[key(when=delivery)] = blob(row(eventTime=stamp, day=day))
        stats = {}
        events, issues, count = self.run_sample(days=30, max_files=30, stats=stats)
        self.assertEqual(self.aws.gets[0], key())
        self.assertEqual({e["day"] for e in events}, set(range(30)))
        self.assertEqual((count, stats["days_sampled"], stats["events"]), (30, 30, 30))
        self.assertEqual((stats["files_listed"], stats["lists"]), (300, 31))
        self.assertTrue(stats["limit_reached"])
        self.assertIn("limit", str(issues))

    def test_hour_sampling_prefers_latest_file_and_represents_quieter_hours(self):
        self.aws.objects = {key(when=NOW - timedelta(minutes=i)): blob(row()) for i in range(60)}
        older = [key(when=NOW - timedelta(hours=i)) for i in (3, 15)]
        for name in older:
            self.aws.objects[name] = blob(row())
        events, issues, count = self.run_sample(days=1, max_files=3)
        self.assertEqual(count, 3)
        self.assertEqual(self.aws.gets[0], key())
        self.assertEqual(set(self.aws.gets), {key(), *older})

    def test_file_listing_and_read_bounds(self):
        self.aws.objects = {key(when=NOW - timedelta(minutes=i)): blob(row()) for i in range(200)}
        stats = {}
        events, issues, count = self.run_sample(max_files=300, stats=stats)
        self.assertEqual((count, len(events), len(self.aws.gets)), (120, 120, 120))
        self.assertEqual(len(set(self.aws.gets)), 120)
        self.assertEqual(stats["files_listed"], 200)
        self.assertTrue(stats["limit_reached"])
        self.assertIn("120", str(issues))
        self.assertIn(key(), self.aws.gets)

    def test_listing_cap_is_global_and_all_locations_receive_fair_share(self):
        more = "eu-west-1"
        for region in (OTHER, more):
            self.aws.objects[key(region)] = blob(row(awsRegion=region))
        self.aws.trails.append(dict(TRAIL, S3KeyPrefix="other/trail"))
        for name, value in list(self.aws.objects.items()):
            self.aws.objects[name.replace("reports/audit", "other/trail")] = value
        stats = {}
        _, issues, count = self.run_sample([REGION, OTHER, more], days=30, stats=stats)
        self.assertEqual(count, 6)
        self.assertEqual(len(set(self.aws.gets)), 6)
        self.assertEqual(stats["lists"], 64)
        self.assertTrue(stats["limit_reached"])
        self.assertIn("listing limit", str(issues))

    def test_two_busy_locations_get_different_days_after_current_day(self):
        self.aws.objects = {}
        for region in (REGION, OTHER):
            for day in range(7):
                delivery = NOW - timedelta(days=day)
                stamp = delivery.strftime("%Y-%m-%dT%H:%M:%SZ")
                self.aws.objects[key(region, delivery)] = blob(row(eventTime=stamp, day=day, awsRegion=region))
        stats = {}
        events, _, count = self.run_sample([REGION, OTHER], max_files=8, stats=stats)
        self.assertEqual(count, 8)
        self.assertEqual(stats["days_sampled"], 7)
        self.assertEqual([event["day"] for event in events[:2]], [0, 0])
        self.assertEqual([event["awsRegion"] for event in events], [REGION, OTHER] * 4)

    def test_busy_current_folder_gets_a_second_listing_before_older_folders_exhaust_budget(self):
        older = key(when=NOW - timedelta(minutes=5))
        self.aws.objects[older] = blob(row())
        def pages(**kwargs):
            if kwargs["Prefix"] != folder():
                return {"IsTruncated": False}
            res = Fake.list_objects_v2(self.aws, **kwargs)
            if kwargs.get("ContinuationToken"):
                res["Contents"] = res["Contents"][:1]
            else:
                res.update(IsTruncated=True, NextContinuationToken="next", Contents=res["Contents"][1:])
            return res
        self.aws.list_objects_v2 = pages
        with patch.object(aws_trails, "MAX_LISTS", 3):
            _, issues, count = self.run_sample(max_files=1)
        self.assertEqual(count, 1)
        self.assertEqual(self.aws.gets, [key()])
        self.assertIn("listing limit", str(issues))

    def test_overlapping_pages_count_each_file_only_once(self):
        def repeated(**kwargs):
            response = Fake.list_objects_v2(self.aws, **kwargs)
            if not kwargs.get("ContinuationToken"):
                response.update(IsTruncated=True, NextContinuationToken="next")
            return response
        self.aws.list_objects_v2 = repeated
        stats = {}
        self.assertEqual(self.run_sample(stats=stats), ([row()], [], 1))
        self.assertEqual(stats["files_listed"], 1)
        self.assertEqual(stats["lists"], 16)
        self.assertEqual(len(self.aws.gets), 1)

    def test_days_sampled_counts_parsed_files_not_failed_reads_or_utc_date_boundaries(self):
        self.aws.objects[key(when=NOW - timedelta(hours=10))] = blob(row(eventCategory="Management"))
        self.aws.objects[key(when=NOW - timedelta(days=3))] = b"invalid"
        stats = {}
        _, issues, count = self.run_sample(stats=stats)
        self.assertEqual((stats["days_sampled"], count, stats["files_listed"]), (1, 2, 3))
        self.assertEqual(stats["events"], 1)
        self.assertIn("unreadable", str(issues))

    def test_byte_limit_is_independent_of_file_cap(self):
        self.aws.objects[key(when=NOW - timedelta(minutes=1))] = blob(row())
        stats = {}
        with patch.object(aws_trails, "TOTAL", len(gzip.decompress(self.aws.objects[key()]))):
            _, issues, count = self.run_sample(stats=stats)
        self.assertEqual(count, 1)
        self.assertEqual(len(self.aws.gets), 1)
        self.assertTrue(stats["limit_reached"])
        self.assertIn("total log reading limit", str(issues))

    def test_invalid_lookback_and_file_budget_never_call_aws(self):
        for kwargs in ({"days": 0}, {"days": 2}, {"days": 31}, {"days": True}, {"days": 1.0},
                       {"days": "7"}, {"max_files": True}, {"max_files": 0}, {"stats": []}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.run_sample(**kwargs)
        self.assertFalse(self.aws.requests)

    @unittest.skipUnless(find_spec("boto3"), "boto3 is optional")
    def test_sdk_contract_with_streaming_body(self):
        import boto3
        from botocore.response import StreamingBody
        from botocore.stub import Stubber

        def stub_client(name):
            return boto3.client(name, region_name=REGION, aws_access_key_id="example",
                                aws_secret_access_key="example")

        trail, s3 = stub_client("cloudtrail"), stub_client("s3")

        class Session:
            def client(self, name, region_name):
                return {"cloudtrail": trail, "s3": s3}[name]

        data = blob(row())
        with Stubber(trail) as trails, Stubber(s3) as logs:
            trails.add_response("describe_trails", {"trailList": [TRAIL]}, {"includeShadowTrails": True})
            ident = dict(Bucket=TRAIL["S3BucketName"], ExpectedBucketOwner=ACCOUNT)
            result = {"IsTruncated": False, "Contents": [{"Key": key(), "Size": len(data), "ETag": '"abc"'}]}
            logs.add_response("list_objects_v2", result, dict(ident, MaxKeys=1000, Prefix=folder()))
            prev = NOW - timedelta(days=1)
            marker = f"{folder(when=prev)}{ACCOUNT}_CloudTrail_{REGION}_{prev:%Y%m%dT%H%MZ}"
            logs.add_response("list_objects_v2", {"IsTruncated": False},
                              dict(ident, MaxKeys=1000, Prefix=folder(when=prev), StartAfter=marker))
            logs.add_response("get_object", {"Body": StreamingBody(io.BytesIO(data), len(data)),
                                             "ContentLength": len(data)},
                              dict(ident, Key=key(), IfMatch='"abc"'))
            self.assertEqual(sample_logs(Session(), ACCOUNT, [REGION], NOW, days=1), ([row()], [], 1))
            trails.assert_no_pending_responses()
            logs.assert_no_pending_responses()
