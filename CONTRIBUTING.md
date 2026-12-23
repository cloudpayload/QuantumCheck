# Contributing

Small and midsize business IT teams can [review one scheduled job](docs/PILOT.md) and share which dates or requests needed follow-up. Security researchers can [reproduce the paired cases](docs/RESEARCH.md) or document a counterexample with fictional data.

Use the [field report](.github/ISSUE_TEMPLATE/field-report.md) for aggregate, authorized observations. Negative results are useful. Report a suspected incorrect approval [privately](SECURITY.md).

## Working on the code

The offline commands use the standard library. The live AWS check uses the optional AWS SDK. Run the suite with and without it.

```sh
python3 -B -m unittest discover -s tests -t . -v
python3 -B -m quantumcheck cases | diff - samples/results.csv
```

Some SDK-specific tests skip when boto3 is absent. Test fixtures use synthetic data. Never commit a real assessment.

## Rules for changes

- Every new reason must be added to `REASONS` in `engine.py` and given plain wording in `report.py`. The tests enforce both.
- A change may make the tool stricter without a new case. A change that lets more evidence pass needs a case, a test and an entry in `docs/METHOD.md` saying why it is safe.
- A level must never be lowered on the reviewer's behalf, and level 1 must never report coverage.
- If the published results change, regenerate `samples/` and explain the difference in `CHANGELOG.md`.
- Use fictional data only. Never commit real logs, bundles, receipts or reports.
