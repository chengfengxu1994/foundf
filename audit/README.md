# Repository audit

`repository_audit.json` is generated from every tracked and untracked, non-ignored public candidate file. The `audit/` output directory itself is excluded from subsequent input enumeration.

Regenerate:

```bash
python -m pytest -q --cov=. --cov-report=json
python scripts/audit_repository.py --root . --coverage coverage.json --output audit/repository_audit.json
```

Schema: `foundf.repository_audit.v1`.

Each file entry contains responsibility, public API, internal/external dependencies, test coverage, known defects, technical debt, security boundary, numerical-correctness status, recommended action, verification status, and source metrics. The top level also includes import cycles and duplicate-implementation areas.

## Verification statuses

- `CHECKED`: inspected by static/content checks but not necessarily executed.
- `VERIFIED`: has measured execution coverage in the current coverage file. This does not prove numerical correctness.
- `UNVERIFIED`: lacks measured execution coverage or has an unclassified file type.
- `NOT_APPLICABLE`: documentation, reviewed media, or test fixtures for which production numerical verification is not applicable.

## Numerical statuses

- `KNOWN_DEFECT`: a specific documented issue exists; do not infer that the whole module is invalid.
- `TESTED_BEHAVIOR_NOT_PROVEN`: behavior has execution coverage but still needs independent mathematical references where relevant.
- `UNVERIFIED`: no numerical evidence was identified.
- `NOT_APPLICABLE`: no numerical behavior is expected.

`exception_suspects_requiring_review_not_automatic_defects` is intentionally not a defect count. Some exception handlers implement deliberate fail-closed or degraded behavior and must be read in context. `numeric_literals`, global mutable assignments, and long modules are review signals, not automatic findings.

The audit does not prove the absence of cycles in dynamic import paths, runtime data correctness, or investment efficacy. Static analysis, independent numerical references, real CI, and public evidence are complementary.
