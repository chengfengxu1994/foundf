# FoundF AI coding agent guide

This file applies to Kimi, Codex, and other coding agents working in the **public sanitized repository**. It grants no access to a real account, device, private checkout, or production environment.

## Required context

Read in order:

1. `README.md`
2. `PUBLIC_RELEASE.md`
3. `docs/PROJECT_VISION.md`
4. `docs/DEVELOPMENT.md`
5. `docs/DATA_SOURCE_SETUP.md` when changing a provider
6. `docs/PUBLIC_SYNC.md` when moving code from a private checkout

Run `git status --short` first. Preserve existing user changes; never reset, overwrite, force-push, or rewrite history.

## Architecture routing

```text
foundf_db
  -> data_provider
  -> factor_engine / quant_strategy / risk_engine
  -> portfolio_manager
  -> portfolio_ai / strategy_manager
```

- Warehouse, schema, migrations: `foundf_db/`
- Providers and scheduling: `data_provider/`
- Factor research and candidates: `factor_engine/`, `research_engine/`, `quant_strategy/`
- Portfolio, valuation, risk: `portfolio_manager/`, `risk_engine/`
- Walk-forward evidence and governance: `backtest_engine/v2/`, `strategy_manager/`
- Read-only API/Dashboard: `api/`
- Offline synthetic demo: `foundf_demo/`
- Simulation-only phone adapters: `deploy/phone/`

## Non-negotiable boundaries

- Never commit `.env`, tokens, API keys, passwords, cookies, device serials, private network addresses, or local absolute paths.
- Never commit runtime `data/`, `reports/`, databases, logs, holdings, transactions, broker exports, UI dumps, or private screenshots.
- Do not add real broker login, real-account capture, or live-order automation.
- External collection, automation, and mutation controls remain disabled by default.
- Missing, stale, non-finite, mixed-currency, ambiguous, or unreconciled inputs fail closed. Do not fill missing values with zero or guesses.
- Demo artifacts belong under `data/demo`; never use `data/finance.duckdb` for tests or demos.
- The sole screenshot exception is a reviewed synthetic demo image under `docs/assets/` explicitly requested for public documentation.
- Do not invent contributors, issues, tests, CI results, performance, adoption, or investment returns.

## Making a change

1. State how the change improves data reliability, portfolio analysis, risk control, or long-term research stability.
2. Locate the authoritative module; avoid duplicating strategy/backtest semantics.
3. Preserve input timestamps, source provenance, decision time, execution time, costs, benchmark identity, and failure codes.
4. Add or update real tests. Do not mock the core calculation, delete a failing regression test, or weaken an assertion merely to pass.
5. Keep normal-input numeric behavior stable unless a versioned contract change is explicitly reviewed.
6. Update adjacent documentation and comments that describe old behavior.
7. Use placeholders in examples; credentials come from the operator’s own official provider account.

## Demo and verification

```bash
python -m pip install -r requirements-dev.txt
python -m foundf_demo run
python -m foundf_demo health
ruff check .
python -m pytest -q -m "not integration"
python -m pytest -q -m integration
python scripts/check_public_snapshot.py
python -m pip check
pip-audit --vulnerability-service osv -r requirements.txt
docker compose config --quiet
docker compose -f docker-compose.yml -f compose.demo.yaml config --quiet
git diff --check
```

For API changes, start Uvicorn and run `scripts/smoke_demo.py` through real HTTP. For Docker changes, build the affected image and run the container demo, not only `compose config`.

Report exact executed commands, pass/fail counts, warnings, unverified platforms, and remaining risks. A syntax/import check is not a substitute for the user scenario.

## Optional simulation tooling

`deploy/phone/phone_client.py` expects an operator-provided ctlphone checkout through `PHONE_CTL_HOME` and an explicitly selected simulated device. Never write real paths or serials back to Git. Do not access any device unless its owner has authorized the exact operation. FoundF public work normally needs no phone operation at all.
