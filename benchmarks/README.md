# Cross-engine numerical and performance benchmark

This is a benchmark adapter, not a replacement for the production walk-forward engine. It proves only the declared synthetic execution contract. It does not demonstrate alpha, live execution quality, or investment returns.

## Common contract

- deterministic seeded business-day prices; the seed and input SHA-256 are in each result;
- signals use data through the previous close and execute at the next session's open;
- all engines receive the same integer-share orders, 100,000 initial cash, and 17.5 bps on each buy and sell, with zero additional slippage;
- sizing uses the lower of previous-close and current-open NAV to avoid borrowing under pre-open resource checks;
- missing/non-finite prices or weights, duplicate dates, non-boolean execution flags, and negative cash fail closed;
- open positions remain marked to market rather than being liquidated on the last bar;
- Backtesting.py is single-asset only in this adapter. Qlib `RollingGen` is a protocol comparison, not an identical NAV implementation.

The raw JSON records full NAV and cost series, per-engine timing/CPU/high-water memory, deviations, order counts, versions, and input hashes. Peak RSS is a process-wide high-water mark shared by engines in one invocation, not an isolated per-engine allocation. Run one engine per process for isolated memory comparisons. CPU and wall-clock results vary with host load; no superiority claim is made.

## Reproduce

Use Python 3.12 for the pinned reference environment. VectorBT 1.2.2 requires pandas 3, so this optional benchmark environment uses pandas 3.1.2; the separate Docker runtime lockfile currently pins pandas 2.3.3. Core CI continues to test Python 3.10 with a compatible pandas 2.x release. External engine packages retain their own licenses, including Backtesting.py's AGPL-3.0-or-later and VectorBT's additional Commons Clause condition; see `THIRD_PARTY_NOTICES.md`.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -c benchmarks/constraints.txt -e '.[dev,benchmark]'
python -m pytest -q tests/test_benchmark_adapter.py tests/test_research_protocol.py
python -m benchmarks.run_benchmark --sizes smoke --output audit/benchmark_smoke.json
python -m benchmarks.run_benchmark --sizes small --output audit/benchmark_small.json
python -m benchmarks.run_benchmark --sizes medium --output audit/benchmark_medium.json
python -m benchmarks.run_benchmark --sizes large --output audit/benchmark_large.json
```

The sizes are `10×1,000`, `100×2,000`, and `1,000×2,000` assets × sessions. A status of `NOT_APPLICABLE` is explicit and never counted as a successful engine comparison. Any engine `ERROR` makes the CLI exit non-zero. Without the optional benchmark extra, `foundf-benchmark --help` still works; actual external-engine execution requires those packages.

## Related verification

`tests/test_benchmark_adapter.py` includes independent cash/notional calculations and actual VectorBT/Backtesting.py execution. `tests/test_research_protocol.py` exercises the DuckDB walk-forward path and Qlib rolling windows. The numerical reference tests separately cover beta, Sharpe, Sortino, CAGR, drawdown, volatility, IC, NAV, costs, turnover, normalization, corporate-action inputs, and FX.
