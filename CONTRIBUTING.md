# Contributing

Field results are the most useful contribution right now. If you run [the AWS validation procedure](docs/AWS_VALIDATION.md) or a pilot, please file a field report from the issue templates, including results that are unfavorable to the method.

## Working on the code

The package has no dependencies. Tests run with the standard library.

```sh
python3 -B -m unittest discover -s tests -t . -v
python3 -B -m quantumcheck cases | diff - samples/results.csv
```

The level 3 example test needs boto3 and is skipped without it.

## Rules for changes

- Every new reason must be added to `REASONS` in `engine.py` and given plain wording in `report.py`. The tests enforce both.
- A change may make the tool stricter without a new case. A change that lets more evidence pass needs a case, a test and an entry in `docs/METHOD.md` saying why it is safe.
- A level must never be lowered on the reviewer's behalf, and level 1 must never report coverage.
- If the published results change, regenerate `samples/` and explain the difference in `CHANGELOG.md`.
- Use fictional data only. Never commit real logs, bundles, receipts or reports.
