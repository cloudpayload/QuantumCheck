# Security

## Reporting a problem

Please report a suspected vulnerability privately through GitHub's "Report a vulnerability" button on this repository's Security tab if available. If unavailable, request a private contact channel from the maintainer without disclosing details. Do not open a public issue for it.

A result that reports SUPPORTED on evidence that is incomplete, repeated or inconsistent is a security bug in this project. Please report it the same way, with a synthetic bundle that reproduces it.

## Keep evidence out of reports

Never attach real log files, bundles, receipts, plans or customer reports to an issue or pull request. They hold account IDs, bucket and object names, principals, request IDs and upload IDs. Reproduce the problem with fictional data, for example by editing the output of `quantumcheck example M01`.

## Network access

Only run a live review against an account you are authorized to review. The Community command `aws` makes read-only AWS calls and processes a sample of existing CloudTrail deliveries in memory. Your AWS configuration and local CLI must be trusted. Sign-in can use local helpers or refresh AWS credentials. Read the [permissions and privacy notes](docs/COMMUNITY.md). Reports can include resource names, application labels, account suffix, timestamps and regions. Keep them local and check masked output before sharing.

The demo, schedule and evidence review commands work offline. Community does not send results to the Advanced Pilot or email anyone. The optional pilot link opens the public site only when selected.

The separate reference uploader in `examples/level3_upload.py` performs real uploads if you run it yourself. The Community review never runs that example.

## Package integrity

Use a trusted download. A checksum shipped with the download can detect accidental changes but does not authenticate the publisher. The portable application checks its bundled AWS libraries before loading them. Build instructions and pinned dependencies are in [the build script](tools/build_community.py) and [SDK versions](tools/sdk-versions.txt).
