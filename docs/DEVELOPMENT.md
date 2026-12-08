# Development guide

## Authoritative module routing

| Change | Start with | Minimum additional verification |
| --- | --- | --- |
| Provider or ingestion | `data_provider/providers/`, `data_provider/validator.py`, `data_provider/scheduler.py` | Synthetic/recorded responses, malformed dates/numbers, empty responses, raw evidence and freshness behavior |
| Warehouse/schema | `foundf_db/warehouse.py`, `foundf_db/schema.py`, `foundf_db/migration.py` | Temporary DuckDB create/reopen, idempotence, conflict handling, migration from the prior schema |
| Factors | `quant_strategy/kernel.py`, `factor_engine/`, `research_engine/` | Hand-calculated values, invalid values, PIT alignment, stability and out-of-sample evidence |
| Candidates | `quant_strategy/daily_candidates.py` | Data freshness, decision time, version/evidence hash, no order amount |
| Walk-forward | `backtest_engine/v2/` | Training cutoff, next-session execution, non-zero costs, benchmark, missing membership and leakage tests |
| Portfolio/risk | `portfolio_manager/`, `risk_engine/` | Currency, external cash flow, valuation coverage, concentration and missing-data gates |
| API/Dashboard | `api/` | Real TestClient and HTTP smoke, missing demo data, read-only/authentication boundaries |
| Demo | `foundf_demo/` | Repeated-run determinism, isolated data root, CLI and read-only health checks |
| Public export | `scripts/check_public_snapshot.py`, `public-sync-allowlist.txt` | Forbidden files, redacted finding output, complete public diff review |

Avoid adding a parallel implementation when the table already names an authoritative module.

## Local setup

Linux/macOS:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

`.env` is optional and ignored by Git. The no-key demo does not read it. Optional source credentials are described in `DATA_SOURCE_SETUP.md`.

## Design conventions

- Distinguish generated time, data-as-of time, publication time, decision time, and execution time.
- Preserve raw provenance; research code does not overwrite raw evidence.
- Monetary values need explicit currency and FX semantics. Do not combine currencies by implication.
- Public APIs project only necessary fields and never return raw broker material or credentials.
- Scheduled work must be idempotent; reruns cannot create duplicate actions.
- External failures return named statuses. Never use fabricated data to make an unavailable service look successful.
- Keep demo writes in `data/demo`; tests use temporary directories and no production paths.

## Commands

```bash
ruff check .
mypy foundf
python scripts/audit_repository.py --root . --fail-on-cycles
python -m pytest -q -m "not integration"
python -m pytest -q -m integration
python -m pytest -q --cov=. --cov-report=term-missing
python scripts/check_public_snapshot.py
python -m pip check
pip-audit --vulnerability-service osv -r requirements.txt
docker compose config --quiet
docker compose -f docker-compose.yml -f compose.demo.yaml config --quiet
git diff --check
```

The repository-wide coverage percentage includes untested legacy/provider modules. Do not relabel it as critical-path coverage or add a cosmetic badge. Improve tests with meaningful invariants and failure cases.

The focused mypy gate covers the stable `foundf` package in the Python 3.12 reference environment. Runtime CI separately tests Python 3.10. Optional cross-engine setup and raw benchmark commands are in `../benchmarks/README.md`; do not install optional engines into a production runtime merely to run core tests.

## Before committing

```bash
git status --short
git diff --check
git diff
```

Search every intended new file for credentials, private addresses, absolute host paths, device serials, account identifiers, and real trading data. Use `docs/PUBLIC_SYNC.md` for private-to-public changes. Do not commit local `.venv`, `.coverage`, coverage reports, DuckDB files, Demo outputs, or logs.
