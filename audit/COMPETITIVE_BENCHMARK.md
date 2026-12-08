# Competitive technical benchmark

## Scope

The suite compares declared software contracts, not ecosystem maturity or investment returns. It uses deterministic synthetic prices, prior-close signals, next-open execution, integer-share orders, shared cash, and the same per-side fee rate, with zero additional slippage. No real account, private dataset, or production strategy is used.

## Reference projects

| Project | Evidence in this phase | Important boundary |
| --- | --- | --- |
| [VectorBT](https://github.com/polakowo/vectorbt) | Actual `Portfolio.from_orders` execution for single- and multi-asset scenarios; full NAV and fee comparison | VectorBT 1.2.2 is Apache-2.0 with Commons Clause. First-use imports and shared-process memory affect measurements |
| [Backtesting.py](https://github.com/kernc/backtesting.py) | Actual single-asset execution with integer orders and explicit `Position.close()` behavior | Multi-asset portfolios are `NOT_APPLICABLE` in this adapter. Backtesting.py is AGPL-3.0-or-later |
| [Qlib](https://github.com/microsoft/qlib) | Actual `RollingGen` window generation and `risk_analysis` references for comparable metric definitions | RollingGen uses calendar-day steps, while FoundF uses calendar months. No identical Qlib execution/NAV result is claimed |
| [Zipline-reloaded](https://github.com/stefan-jansen/zipline-reloaded) | Methodology/reference only in this phase | No Zipline execution or performance result is claimed |
| [LEAN](https://github.com/QuantConnect/Lean) | Methodology/reference only in this phase | No LEAN execution, brokerage, or market-coverage result is claimed |

## Numerical comparison

FoundF's stable API is independently checked with hand formulas, NumPy/pandas, and property-based invariants. The Qlib comparison uses `N=252` to avoid mixing its default daily scaler (238) with FoundF's explicit 252-period convention. Qlib arithmetic information ratio is compared with FoundF's zero-risk-free-rate Sharpe; compounded annual return and drawdown use Qlib's `product` mode. Qlib's arithmetic-return accumulation and log-return volatility are deliberately not relabeled as FoundF's geometric NAV or simple-return volatility.

The execution comparison catches actual adapter defects rather than treating every numerical difference as a library bug. Corrections included fee-aware cash sizing, overnight-gap accounting, integer-share identity, and explicit closing of existing Backtesting.py positions.

## Result artifacts and reproduction

- `benchmark_smoke.json`: quick five-scenario contract check; its short walk-forward input can be explicitly `NOT_APPLICABLE`.
- `benchmark_small.json`: 10 assets × 1,000 sessions.
- `benchmark_medium.json`: 100 assets × 2,000 sessions, including DuckDB walk-forward and Qlib rolling-window generation.
- `benchmark_large.json`: 1,000 assets × 2,000 sessions for the four execution/research scenarios. Walk-forward is `NOT_RUN` in this bounded pass; see Issue #10.

```bash
python -m pip install -c benchmarks/constraints.txt -e '.[dev,benchmark]'
python -m benchmarks.run_benchmark --sizes small --output audit/benchmark_small.json
python -m benchmarks.run_benchmark --sizes medium --output audit/benchmark_medium.json
python -m benchmarks.run_benchmark \
  --sizes large \
  --scenarios buy_and_hold,moving_average_crossover,monthly_equal_weight,multifactor_ranking \
  --output audit/benchmark_large.json
```

The large walk-forward command is intentionally separate and has no preclaimed result:

```bash
python -m benchmarks.run_benchmark --sizes large \
  --scenarios walk_forward_research \
  --output audit/benchmark_large_walk_forward.json
```

Every JSON report contains input/source hashes, dependency versions, full NAV/cost series, timing, CPU, process-wide peak RSS, deviations, and status fields. Peak RSS is not isolated per engine; imports and first-use initialization are included. Host load affects wall time. No performance ordering is inferred from these measurements.

## Remaining research gaps

Synthetic prices cannot prove alpha, production returns, real exchange-calendar correctness, corporate-action completeness, delisting loss severity, or live execution. Legally redistributable real-market boundary fixtures are tracked in Issue #4. Versioned migration of the legacy beta path remains Issue #3. Provider-recorded responses remain Issue #2. FoundF does not attempt to match the breadth of LEAN, Qlib, or Zipline by adding unvalidated features.
