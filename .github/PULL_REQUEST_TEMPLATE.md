## Problem and change

<!-- Describe the observed problem, scoped fix, and affected contracts. Link a genuine Issue when available. -->

## Evidence

<!-- List exact commands, OS/Python/Docker versions, test counts, coverage impact, and real demo/HTTP results. -->

## Failure and compatibility behavior

<!-- Explain invalid-input behavior, PIT/data-leakage impact, backward compatibility, and anything not verified. -->

## Checklist

- [ ] Tests exercise the real changed behavior without mocking its core calculation.
- [ ] Existing failures were not deleted or weakened to obtain a PASS.
- [ ] Documentation and comments match the new behavior.
- [ ] No credentials, private addresses, account data, runtime databases, logs, or unreviewed screenshots are included.
- [ ] External collection, automation, and real-account execution remain disabled.
- [ ] `ruff check .` and the applicable unit/integration tests pass.
- [ ] `python scripts/check_public_snapshot.py` and `git diff --check` pass.
- [ ] Dependency/security impacts are disclosed, with actual scan results.
- [ ] Remaining limitations and unverified platforms are stated below.

## Remaining risks
