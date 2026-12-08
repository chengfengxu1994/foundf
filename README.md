# FoundF

**Auditable, local-first investment research with Python and DuckDB.**

[中文文档](README_zh-CN.md) · [Reproducible demo](docs/DEMO.md) · [Contributing](CONTRIBUTING.md) · [Roadmap](ROADMAP.md)

[![CI](https://github.com/chengfengxu1994/foundf/actions/workflows/ci.yml/badge.svg)](https://github.com/chengfengxu1994/foundf/actions/workflows/ci.yml)
[![Security](https://github.com/chengfengxu1994/foundf/actions/workflows/security.yml/badge.svg)](https://github.com/chengfengxu1994/foundf/actions/workflows/security.yml)

> **Project status:** pre-1.0 development snapshot. The synthetic demo and its test suite are runnable; production investment workflows are not claimed as validated. No formal public Release has been published. FoundF is licensed under [Apache-2.0](LICENSE); see [License](#license) and [NOTICE](NOTICE).

## Why FoundF?

Investment research often breaks down between a notebook, a data download, and an unattended script: source timestamps disappear, missing values become zeros, a backtest sees future rows, and a result cannot be reproduced later.

FoundF is a narrow attempt to make that chain auditable on a personal machine or NAS:

- keep market, fundamental, event, portfolio, and research evidence in a local DuckDB warehouse;
- make provider, point-in-time, price-basis, cost, benchmark, and portfolio contracts explicit;
- reject missing, stale, non-finite, mixed-up, or unreconciled inputs instead of silently inventing values;
- separate research signals, simulated-account observation, and any private production deployment;
- expose a read-only API and dashboard rather than an autonomous trading bot.

FoundF is research software, not financial advice. Synthetic metrics are test output, never expected investment returns.

## What is implemented

| Area | Current public capability |
| --- | --- |
| Warehouse | DuckDB schema, idempotent writes, analytical views, raw-input and backup boundaries |
| Data access | Provider contracts and adapters for public or credential-based sources; no credentials bundled |
| Factors | Value, quality, growth, momentum, and risk calculations with explicit price-proxy labels |
| Walk-forward | Historical membership, training-only callbacks, next-session execution, non-zero costs, benchmark evidence |
| Portfolio/risk | Cash-flow-adjusted unit NAV, drawdown, concentration and pre-trade risk projections |
| Governance | Versioned candidates, freeze records, and strict evidence adapters; no automatic production changes |
| Dashboard | FastAPI read-only endpoints, an existing portfolio projection, and a synthetic research console |
| Demo | Deterministic synthetic inputs, real factor calculation, real walk-forward execution, and health checks |

Important limitations are listed below and in [ROADMAP.md](ROADMAP.md). The presence of a module is not evidence of investment performance.

## Quick start: no API keys, no external market calls

### Linux / macOS

```bash
git clone https://github.com/chengfengxu1994/foundf.git
cd foundf
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
python -m foundf_demo run
python -m foundf_demo health
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

### Windows PowerShell

```powershell
git clone https://github.com/chengfengxu1994/foundf.git
Set-Location foundf
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
python -m foundf_demo run
python -m foundf_demo health
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000/demo**. The CLI creates only `data/demo/demo.duckdb`, `data/demo/latest.json`, and `data/demo/walk_forward_evidence.json` by default. It does not open `data/finance.duckdb`.

The demo currently generates **7,038 synthetic rows** and executes **7 out-of-sample windows** through `quant_strategy.kernel` and `backtest_engine.v2`. These counts are smoke-test expectations, not a claim of historical market coverage.

### Docker Compose

Docker alone is sufficient; no host Python environment or `.env` file is required:

```bash
docker compose -f docker-compose.yml -f compose.demo.yaml up --build
```

Open **http://127.0.0.1:8000/demo**. Compose runs `demo-init` to completion before starting `api`, uses an isolated named volume, disables external collection, and binds the host port to loopback. Set `FOUNDF_API_PORT` if port 8000 is occupied.

```bash
docker compose -f docker-compose.yml -f compose.demo.yaml ps
# Stop services while retaining the synthetic volume:
docker compose -f docker-compose.yml -f compose.demo.yaml down
```

Images use official PyPI by default. For a network that requires another public Python package index, build with `--build-arg PIP_INDEX_URL=https://your-index.example/simple`; no private mirror is required.

## Dashboard screenshot

This is an actual Chromium capture of the running Docker demo, not a design mockup. All symbols and values are synthetic.

![FoundF synthetic research dashboard showing real factor and walk-forward results](docs/assets/dashboard-demo.png)

## Architecture

```mermaid
flowchart LR
    A[Provider adapters] --> B[Raw evidence and validation]
    B --> C[(DuckDB warehouse)]
    S[Deterministic synthetic generator] --> D[(Isolated demo.duckdb)]
    C --> E[Factor and portfolio engines]
    D --> E
    E --> F[Walk-forward engine]
    E --> G[Risk and performance contracts]
    F --> H[Strategy evidence governance]
    G --> I[Read-only FastAPI / Dashboard]
    H --> I
    D --> I
    J[Private operator inputs] -. never bundled .-> C
```

The main source routing is:

```text
foundf_db → data_provider → factor_engine / quant_strategy / risk_engine
          → portfolio_manager → portfolio_ai / strategy_manager
```

`backtest_engine/v2` contains the strict walk-forward evidence engine. `foundf_demo` is orchestration only: it calls those real implementations rather than replacing them with mocks.

## How this differs from general quant frameworks

FoundF does not try to replace Qlib, LEAN, Backtrader, or broker-specific execution frameworks. Those projects offer broader research or trading ecosystems. FoundF is intentionally narrower: a local DuckDB data asset, explicit evidence/failure contracts, personal portfolio risk, and a small reproducible NAS-friendly deployment.

It currently lacks their breadth of instruments, execution venues, distributed scaling, and mature community validation. Choose FoundF for inspecting and improving this specific fail-closed research approach, not as a drop-in institutional trading stack.

## Research, simulation, and real accounts

| Mode | Data and side effects | Public status |
| --- | --- | --- |
| Research demo | Deterministic synthetic data; local demo files only | Supported and tested |
| External-data research | Operator-supplied public data or separately obtained credentials | Adapters included; availability and terms vary |
| Simulated-account observation | Clearly identified simulation pages and reconciliation contracts | Adapters only; requires operator-owned device and separate tools |
| Real-account execution | Real funds, broker login, or orders | **Not included or enabled by this public repository** |

No demo or test should contact a broker, submit an order, read a private account, or enable production automation.

## Optional real data sources

The demo needs none of these. For external research, each operator must obtain and configure their own credentials and verify provider terms, quotas, storage rights, and redistribution rights. See [docs/DATA_SOURCE_SETUP.md](docs/DATA_SOURCE_SETUP.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

```bash
cp .env.example .env
# Keep real values local. Never commit .env.
```

## Python package API

Install the typed public API with `python -m pip install .`, or use `python -m pip install '.[dev]'` for development tools and `python -m pip install '.[benchmark]'` for optional cross-engine adapters.

```python
from foundf import simple_returns, annualized_sharpe

returns = simple_returns([100.0, 101.0, 99.0, 104.0])
print(annualized_sharpe(returns))
```

See [API reference](docs/API_REFERENCE.md), the [minimal script](examples/minimal_research.py), and the [notebook example](examples/minimal_research.ipynb). Build wheel and sdist with `python -m build --wheel --sdist`.

The [cross-engine benchmark](benchmarks/README.md) publishes its exact execution contract, pinned optional environment, full NAV/cost series, and raw timing data. External engines retain their own licenses; the benchmark extra is not needed for the core demo.

## Development and verification

```bash
ruff check .
mypy foundf
python scripts/audit_repository.py --root . --fail-on-cycles
python -m pytest -q -m "not integration"
python -m pytest -q -m integration
python scripts/check_public_snapshot.py
pip-audit --vulnerability-service osv -r requirements.txt
docker compose config --quiet
git diff --check
```

CI publishes measured repository-wide coverage artifacts without a cosmetic percentage threshold; it does not display an invented coverage badge. See [CONTRIBUTING.md](CONTRIBUTING.md) for change boundaries and [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for module-specific checks.

## Current limitations

- Several fundamental-looking factors remain price/volume proxies; the demo labels them and does not present them as accounting fundamentals.
- Real historical universe membership, total-return inputs, and qualified benchmarks must be supplied and approved for production-grade evidence.
- Multiple research/backtest modules remain to be consolidated; results from different engines are not automatically comparable.
- Cross-currency portfolio values are not a precise household NAV without complete holdings, FX, fees, and reconciliation.
- The public snapshot excludes private production fixes and operational history until each path passes the allowlist export review.
- The dashboard is not a real-time trading terminal. External collection is off by default.
- The full public test suite is new and does not yet cover every provider or legacy module.

## Community and maintenance

- [Contributing guide](CONTRIBUTING.md)
- [Code of conduct](CODE_OF_CONDUCT.md)
- [Security policy](SECURITY.md)
- [Changelog](CHANGELOG.md)
- [Roadmap](ROADMAP.md)
- [Release process](docs/RELEASING.md)
- [Private-to-public synchronization boundary](docs/PUBLIC_SYNC.md)
- [Citation metadata](CITATION.cff)

Maintainer: [@chengfengxu1994](https://github.com/chengfengxu1994).

## License

FoundF source code and documentation are licensed under the [Apache License 2.0](LICENSE), following the maintainer’s explicit Apache-2.0 selection and the public ownership/third-party review. Attribution and applicable notices are retained in [NOTICE](NOTICE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Third-party dependency and data-service licenses remain with their respective owners; the project license does not grant market-data or brokerage-record rights.
