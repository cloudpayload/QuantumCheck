"""Reference upload client for level 3. Uploads one file and writes a receipt per request.

Levels 1 and 2 need no client changes and do not use this script.

This script needs boto3, which the package itself does not depend on. It sends
one PutObject for a small file, or one start request, one request per part and
one completion request for a larger file. SDK retries are turned off so that
every attempt is one request with one receipt. If a call fails, the receipts
gathered so far are still written, the error is raised, and nothing is cleaned
up: an unfinished multipart upload stays in place for the operator to review.

    pip install . boto3
    python3 examples/level3_upload.py archive.bin my-bucket archive/2026-12-21.bin \
        --run run-1 --receipts receipts.json

Receipts hold object names, request IDs and upload IDs. Keep them private.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from quantumcheck.receipts import from_response

MIB = 1024 * 1024


def upload(client, path, bucket, key, run, part_bytes=8 * MIB, receipts=None):
    """Upload `path` with low-level calls. Return the list of receipts, one per request."""
    receipts = [] if receipts is None else receipts
    target = dict(Bucket=bucket, Key=key)
    if path.stat().st_size < part_bytes:
        with path.open("rb") as body:
            result = client.put_object(Body=body, **target)
        receipts.append(from_response(run, "PutObject", target, result))
        return receipts

    result = client.create_multipart_upload(**target)
    receipts.append(from_response(run, "CreateMultipartUpload", target, result))
    session = result["UploadId"]
    listed = []
    with path.open("rb") as body:
        number = 0
        while True:
            chunk = body.read(part_bytes)
            if not chunk:
                break
            number += 1
            args = dict(target, UploadId=session, PartNumber=number)
            result = client.upload_part(Body=chunk, **args)
            receipts.append(from_response(run, "UploadPart", args, result))
            listed.append({"PartNumber": number, "ETag": result["ETag"]})
    args = dict(target, UploadId=session, MultipartUpload={"Parts": listed})
    result = client.complete_multipart_upload(**args)
    receipts.append(from_response(run, "CompleteMultipartUpload", args, result))
    return receipts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path)
    parser.add_argument("bucket")
    parser.add_argument("key")
    parser.add_argument("--run", required=True, help="Run label from the schedule")
    parser.add_argument("--receipts", type=Path, required=True, help="Where to write receipts")
    parser.add_argument("--part-mib", type=int, default=8)
    args = parser.parse_args(argv)

    if not 5 <= args.part_mib <= 5120:
        parser.error("Choose a part size between 5 and 5120 MiB")
    if not args.file.is_file() or args.file.stat().st_size > args.part_mib * MIB * 10000:
        parser.error("Choose a regular test file that fits in 10,000 parts")

    import boto3
    from botocore.config import Config

    # Reserve a private new file before sending anything to S3.
    with open(args.receipts, "x", encoding="utf-8",
              opener=lambda path, flags: os.open(path, flags, 0o600)) as output:
        client = boto3.client("s3", config=Config(retries={"total_max_attempts": 1}))
        receipts = []
        try:
            upload(client, args.file, args.bucket, args.key, args.run, args.part_mib * MIB, receipts)
        finally:
            json.dump(receipts, output, indent=1)
    print(f"{len(receipts)} receipts written", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
