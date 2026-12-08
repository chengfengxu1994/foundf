# Roadmap

This roadmap describes maintenance priorities, not promised delivery dates or investment outcomes. Priorities are data reliability → portfolio analysis → risk control → quantitative strategy → optional AI assistance.

## 0.1.0 — reproducible public research foundation

Target: a legally licensed, fresh-cloneable research snapshot with credible CI.

- Keep the maintainer-approved Apache-2.0 license, NOTICE, and third-party obligations aligned with every public export.
- Merge and review the no-key demo, test suite, Docker deployment, and community documentation.
- Keep all CI badges tied to actual workflow runs and publish measured coverage artifacts.
- Add recorded-response contract tests for provider parsing and malformed upstream responses.
- Publish `0.1.0` only after maintainer approval and the documented release checklist passes.

## 0.2.0 — stronger data and factor evidence

- Expand provider tests with redacted, legally redistributable recorded fixtures and explicit freshness/failure cases.
- Improve point-in-time universe, delisting, suspension, total-return, and benchmark evidence coverage.
- Separate accounting fundamentals from price/volume proxies in both names and calculations.
- Add numeric parity and invariant tests for every supported factor path.
- Document supported data-source versions, quotas, storage rights, and known failure modes.

## 0.3.0 — converged research and portfolio contracts

- Consolidate overlapping research/backtest entry points behind explicitly versioned contracts.
- Resolve known factor limitations, including date-aligned market beta, through a superseding version rather than silent changes.
- Expand portfolio tests for fees, external cash flows, corporate actions, currencies, and incomplete reconciliation.
- Add reproducible multi-asset research bundles with hashes and clear evidence levels.
- Maintain fail-closed behavior; no automatic production strategy promotion.

## Later / conditional

- Optional AI-assisted research summaries only after privacy, source attribution, output validation, and deterministic fallback review.
- Additional dashboard accessibility and localization work.
- Expand the initial cross-engine benchmark with legally redistributable real-market fixtures, per-engine process isolation, and bounded large-scale walk-forward runs. Continue to publish hardware, dataset size, methodology, raw results, and repeatable commands; do not infer investment performance from synthetic inputs.
- Simulated-account integrations only with clearly identified simulation accounts and operator-owned devices.

Real-account automation is not a public roadmap item.

## Maintenance cadence

- Triage new Issues and security reports weekly.
- Review dependency and security workflow results weekly.
- Re-run the clean demo on each supported Python/OS combination for every release candidate.
- Reassess this roadmap after each tagged release using verified gaps rather than feature count.
