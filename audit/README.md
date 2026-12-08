# Repository audit

`repository_audit.json` is generated from every tracked and untracked, non-ignored public candidate file. The `audit/` output directory itself is excluded from subsequent input enumeration. `repository.head_sha` is the checkout HEAD when the audit starts; it is not a claim that a later review commit has the same identity. Use the export/provenance hashes to bind the reviewed content.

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

`independent_tests` links review signals to real test files without claiming that coverage is mathematical proof. `--fail-on-cycles` makes detected static import cycles a non-zero CLI result.

Other evidence:

- `NUMERICAL_CORRECTNESS.md`: independent formulas, known defects, and legacy compatibility.
- `COMPETITIVE_BENCHMARK.md`: actual versus reference-only project comparisons and benchmark limitations.
- `benchmark_smoke.json`, `benchmark_small.json`, `benchmark_medium.json`, and `benchmark_large.json`: generated synthetic results with their own status and scope; absent/not-run scenarios are not successes.
- `sbom.cyclonedx.json`: dependencies from the reviewed runtime lockfile, not the optional benchmark environment.
- `public_export_verification.json`: ignored local/CI-generated report with allowlist/content-policy results and source hashes, excluding the generated report itself. Obtain the reviewed run artifact rather than treating a local mutable report as committed source.
- `release_provenance.json`: CI-generated artifact and evidence hashes. `GENERATED_NOT_RELEASED` is not a signature or an approval.

The audit does not prove the absence of cycles in dynamic import paths, runtime data correctness, or investment efficacy. Static analysis, independent numerical references, real CI, and public evidence are complementary.
