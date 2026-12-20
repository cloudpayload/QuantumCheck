# Security

## Reporting a problem

Please report a suspected vulnerability privately through GitHub's "Report a vulnerability" button on this repository's Security tab if available. If unavailable, request a private contact channel from the maintainer without disclosing details. Do not open a public issue for it.

A result that reports SUPPORTED on evidence that is incomplete, repeated or inconsistent is a security bug in this project. Please report it the same way, with a synthetic bundle that reproduces it.

## Keep evidence out of reports

Never attach real log files, bundles, receipts, plans or customer reports to an issue or pull request. They hold account IDs, bucket and object names, principals, request IDs and upload IDs. Reproduce the problem with fictional data, for example by editing the output of `quantumcheck example M01`.

## What this tool does not do

The package makes no network calls, stores no credentials and changes nothing in AWS. It reads local files and writes local files.

The optional reference client in `examples/level3_upload.py` is the one exception. It uploads a file you name to a bucket you name, through boto3 and your own AWS credentials. Nothing else in this repository calls it.
