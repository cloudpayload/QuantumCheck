# Reproduce a post-quantum TLS coverage claim

**Can an analyst tell whether every scheduled S3 upload is represented by looking only at the logged requests?** Start with two synthetic cases whose CloudTrail records are identical. Then hold the log and schedule fixed and change a single piece of evidence.

All exercises run offline with Python 3.10 or later. You can [read the paired results](../samples/research_comparison.md) before running them. The [method](METHOD.md) defines the three review levels and the [case generator](../quantumcheck/examples.py) defines the fixtures.

## Reproduce the two-upload comparison

The [AWS record](VALIDATION_RECORD.md) describes one maintainer-run pilot and two changes made to separate copies of its records. The exercise here generates new, fictional inputs. It tests whether the collector and decision rules distinguish a gap from a classical exchange.

```sh
python3 -m examples.pilot_replay
python3 -m unittest tests.test_pilot_replay -v
```

| Synthetic input | Hybrid / observed | Matching parts / stored | Jobs linked | Level 1 | Level 2 |
|---|---:|---:|---:|---|---|
| Original pattern | 35/35 | 32/32 | 2/2 | SUPPORTED | HOLD |
| Remove one part event | 34/34 | 31/32 | 1/2 | SUPPORTED | HOLD |
| Change one part to classical | 34/35 | 31/32 | 1/2 | HOLD | HOLD |

The schedule and S3 metadata stay fixed. The second row loses a record. The third retains all 32 part events, but one fails the TLS check. In both variants, inspect the reason for the multipart job. The matching count alone cannot distinguish them.

All five reviewer confirmations remain unset, as they were in the solo pilot. Level 2 therefore stays on hold even in the first row. The replay uses no private evidence, AWS credentials or client receipts. It tests the decision logic and makes no network calls.

## 1. Reproduce the baseline

From the repository root, record the commit and interpreter version, then compare the generated CSV with the published results.

```sh
git rev-parse HEAD
python3 --version
python3 -m quantumcheck --version
python3 -m quantumcheck cases | diff - samples/results.csv
python3 -B -m unittest discover -s tests -t .
```

An empty diff means the case table reproduced. The optional uploader tests use a stubbed AWS client and skip when boto3 is absent. Reproducing the table checks consistency with the published fixtures. It cannot establish accuracy in a live environment.

## 2. Hold the log fixed

Run this from the repository root. The first assertion compares the complete log lists. It would fail if even one event differed.

```sh
python3 - <<'PY'
from quantumcheck.cli import run
from quantumcheck.examples import cases

data = cases()
assert data["C03"]["logs"] == data["C04"]["logs"]
for name in ("C03", "C04"):
    observed = run(data[name], 1)
    scheduled = run(data[name], 2)
    print(name, observed["hybrid"], observed["observed"],
          scheduled["linked"], scheduled["planned"], scheduled["decision"])
PY
```

| Case | Hybrid requests | Recorded requests | Matched runs | Planned runs | Level 2 |
|---|---:|---:|---:|---:|---|
| C03 | 8 | 8 | 8 | 10 | HOLD |
| C04 | 8 | 8 | 8 | 8 | SUPPORTED |

The schedule and matching object inventory differ. The two bundles also carry different receipts, which level 2 ignores. Because the logs are identical, any method using just those records receives the same input for both cases.

## 3. Isolate one change at a time

Use M01 as the control. Change only the source named in each row. Compare level 2 with level 3.

| Pair | Changed input | Question |
|---|---|---|
| M01 and M14 | S3 part count | Do 32 logged part numbers support an object that reports 33 parts? |
| M01 and M04 | Client receipts | Which level needs a receipt for part 17? |
| M01 and M09 | Custody confirmation | Can every technical check match while the overall decision remains open? |

```sh
python3 -m quantumcheck case M14 --level 2
python3 -m quantumcheck case M04 --level 3
python3 -m quantumcheck case M09 --level 2
```

The [paired results](../samples/research_comparison.md) include the expected decisions. Each pair is checked by [automated tests](../tests/test_audiences.py). For a harder example, compare M13 with M01. Both have 34 recorded requests, but M13 repeats a part number. That comparison changes both log and receipt data.

## 4. Design an independent evaluation

Choose a narrow question before collecting results. For example, does an analyst using the tool identify missing part events more often than an analyst following a written checklist with the same evidence?

1. Define the unit of analysis, expected decisions and reasons in advance. Separate a missing event from a failed transfer. Include a category for cases where the correct outcome is unknown.
2. Start with an [authorized sandbox](AWS_VALIDATION.md). Preserve the originals. Have a person outside the review team create labeled copies for controlled tests. Keep unchanged cases and mark edited copies as synthetic. Never change custody confirmations to force a pass.
3. Give both groups access to the same kinds of evidence. Randomize assignment. Keep the expected labels hidden and avoid showing the same reviewer multiple variants of one run.
4. Record counts of unsupported approvals, unnecessary holds, unresolved cases and correctly identified gaps. Report review time separately from evidence preparation time. Count a correct HOLD for the wrong reason separately.
5. Publish sample sizes and limitations alongside the results. Keep observed behavior, deliberately modified copies and synthetic fixtures in separate tables. The 28 bundled cases are hand-selected examples. Their pass rate cannot estimate the frequency of gaps in the field.

## Share a finding

Use the [field report template](../.github/ISSUE_TEMPLATE/field-report.md) for aggregate findings and include the case IDs, version, review level and expected versus actual behavior. Cite the [software](../CITATION.cff) and record the commit. Keep real logs, object keys, account IDs, run labels, receipts and report files private. Follow [security reporting guidance](../SECURITY.md) for suspected incorrect approvals.
