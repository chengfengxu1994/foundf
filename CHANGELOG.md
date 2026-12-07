# Changelog

All notable public changes are documented here. The project intends to follow [Semantic Versioning](https://semver.org/) once the first release is tagged.

## [Unreleased]

### Added

- Apache-2.0 LICENSE and NOTICE after explicit maintainer license selection and public ownership/third-party review.
- Deterministic, no-key synthetic demo with isolated DuckDB initialization, factor calculation, walk-forward evidence, and read-only health checks.
- Read-only `/api/demo` endpoint and `/demo` research dashboard, plus an actual browser-captured synthetic screenshot.
- Lightweight Dashboard/Demo image and Compose initialization flow using an isolated named volume.
- Unit and integration tests for validation, DuckDB, factor arithmetic, point-in-time walk-forward behavior, portfolio/risk calculations, API contracts, and public-file policy.
- GitHub Actions for Linux/Windows tests, coverage, HTTP smoke tests, Docker builds, secret scanning, dependency review, and OSV dependency audits.
- Daily regression, weekly full-validation, and monthly read-only maintenance workflows.
- Extensive provider, PIT input, portfolio, governance, authentication, data-health, and scheduler regression tests, plus a date-aligned beta successor helper.
- English and Chinese READMEs, contributor/security/community documents, roadmap, citation metadata, issue/PR templates, release process, and reviewed public-export tooling.

### Fixed

- Restored missing Docker dependency and runtime Dockerfiles used by the public Compose configuration.
- Disabled external market collection by default in the public deployment.
- Rejected invalid warehouse conflict strategies instead of silently treating them as `ignore`.
- Rejected malformed, non-finite, non-positive, or negative-volume inputs in data validation paths covered by tests.
- Preserved active RUNNING scheduler receipts on lock contention and marked empty/invalid provider results as partial failures.
- Added non-blocking writer locks for both POSIX (`fcntl`) and Windows (`msvcrt`) instead of importing a Unix-only module unconditionally.
- Ignored non-manifest directories when selecting the latest backup manifest.
- Rejected non-finite/non-positive prices in the pure factor kernel and excluded them in the stateful factor engine.
- Removed an unnecessary pytest import mode that conflicted with coverage collection in the public suite.

### Security

- Added positive-allowlist public snapshot checks and an export tool that never copies Git history or pushes automatically.
- No real account, device, private runtime data, or live-trading capability was added.

## Initial public snapshot

The initial sanitized snapshot was published on 2026-09-01 without a version tag or formal Release. It is not assigned a retroactive version number.
