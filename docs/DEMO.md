# Reproducible synthetic demo

## Purpose

The demo proves that a fresh public checkout can initialize DuckDB, execute the real factor kernel, run the real walk-forward engine, expose a read-only API, and render a dashboard without credentials or network data.

It does not validate a market strategy or predict returns.

## Run

```bash
python -m pip install -r requirements-dev.txt
python -m foundf_demo run
python -m foundf_demo health
```

Use `python -m foundf_demo init` when only the database/schema initialization is needed. Add `--root /path/to/demo` to redirect every artifact. By default, artifacts are written to `data/demo` (or `$FOUNDF_DATA_ROOT/demo`).

## Actual execution path

1. `foundf_demo.synthetic` uses NumPy PCG64 with seed `20260901` to generate weekday prices for eight synthetic assets and one synthetic benchmark from 2022-01-03 through 2024-12-31.
2. `foundf_db.Warehouse` initializes the existing schema in `demo.duckdb` and idempotently replaces only namespaced synthetic rows.
3. `quant_strategy.kernel` calculates the latest five-bucket scores, capped weights, correlation adjustments, and cash weight.
4. `backtest_engine.v2.runner` adapts the actual multi-factor callback.
5. `backtest_engine.v2.WalkForwardEngine` executes 12-month training / 3-month test / 3-month step windows with next-session open execution and a non-zero cost model.
6. The CLI atomically writes `latest.json` and `walk_forward_evidence.json`; health checks open DuckDB read-only.

No step mocks the factor or walk-forward calculation.

## Verified reference shape

A local run on 2026-12-07 produced:

- 7,038 price rows;
- 783 weekday sessions per symbol;
- 8 synthetic assets plus 1 synthetic benchmark;
- 7 walk-forward windows;
- dataset SHA-256 `81926f40c9fc42b4ea8d8d121e6285b338d9ba14e1b28338d1f43285c74fc3f5`;
- all health checks passing.

The dataset is intended to be deterministic. Tests compare repeated-run hashes and metrics on the same environment; bit-for-bit numerical parity across every future NumPy/Python version is not claimed.

## HTTP smoke

```bash
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
# In another shell:
FOUNDF_SMOKE_URL=http://127.0.0.1:8000 python scripts/smoke_demo.py
```

The smoke checks `/api/status`, `/api/demo`, and `/demo`, including the synthetic/research-only contract and disabled automatic trade flag. A read request never initializes missing demo data.

## Docker

```bash
docker compose -f docker-compose.yml -f compose.demo.yaml up --build
```

The `demo-init` service must complete successfully before `api` starts. The named volume is independent of any bind-mounted production data. Set `FOUNDF_API_PORT` to use another host port.

## Failure behavior

`python -m foundf_demo health` returns exit code 1 if the database or result is missing, malformed, non-synthetic, or lacks the research-only/no-automatic-trade flags. The command does not create missing artifacts during health checking.

The synthetic weekday sequence is not an exchange calendar. Proxy factors, simplified execution, and synthetic prices make the result unsuitable for investment decisions.
