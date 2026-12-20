"""Estimate the CloudTrail charge for logging scheduled uploads. Arithmetic only.

The default price is the published rate for data events delivered to Amazon S3
when this file was written. Check the current AWS CloudTrail pricing page and
pass the rate that applies to you.
"""
import math

MIB = 1024 * 1024
GIB = 1024 * MIB
MAX_PARTS = 10_000
USD_PER_100K_DATA_EVENTS = 0.10


def requests_per_upload(size_bytes, part_bytes=8 * MIB, threshold_bytes=8 * MIB):
    """Return (requests, parts) for one upload, using the AWS CLI's default transfer rules.

    Below the threshold the client sends one PutObject. At or above it the client sends a
    start request, one request per part and a completion request. If the part size would
    need more than 10,000 parts, the client doubles it until the upload fits.
    Other clients, and the CLI's other transfer modes, can choose different part sizes.
    """
    if size_bytes <= 0 or part_bytes <= 0 or threshold_bytes <= 0:
        raise ValueError("Sizes must be positive")
    if size_bytes < threshold_bytes:
        return 1, 0
    while math.ceil(size_bytes / part_bytes) > MAX_PARTS:
        part_bytes *= 2
    parts = math.ceil(size_bytes / part_bytes)
    return parts + 2, parts


def estimate(size_bytes, runs_per_month=30, part_bytes=8 * MIB, threshold_bytes=8 * MIB,
             usd_per_100k=USD_PER_100K_DATA_EVENTS, other_events_per_run=0):
    """Return the monthly event count and CloudTrail data event charge for one upload job."""
    if runs_per_month <= 0 or usd_per_100k < 0 or other_events_per_run < 0:
        raise ValueError("Invalid rate or count")
    requests, parts = requests_per_upload(size_bytes, part_bytes, threshold_bytes)
    events = (requests + other_events_per_run) * runs_per_month
    return dict(parts=parts, requests_per_run=requests, events_per_month=events,
                usd_per_month=events / 100_000 * usd_per_100k)


def table(sizes=(100 * MIB, GIB, 10 * GIB, 100 * GIB, 1024 * GIB), **options):
    """Return rows of (size in bytes, estimate) for a few archive sizes."""
    return [(size, estimate(size, **options)) for size in sizes]
