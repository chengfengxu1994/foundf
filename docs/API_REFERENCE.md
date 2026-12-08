# Public API reference

The stable typed entry point is the `foundf` package. It uses the single version constant `foundf.__version__`; FastAPI `/api/status` reports the same value. The package includes `py.typed` for PEP 561-aware type checkers.

```python
import foundf

returns = foundf.simple_returns([100.0, 101.0, 99.0])
sharpe = foundf.annualized_sharpe(returns)
```

## Metrics

| Function | Contract |
| --- | --- |
| `simple_returns(prices)` | Positive finite prices → consecutive simple returns; at least two prices required |
| `annualized_volatility(returns, *, periods_per_year=252, ddof=1)` | Sample standard deviation scaled by the square root of periods |
| `annualized_sharpe(returns, *, risk_free_rate_per_period=0.0, periods_per_year=252, ddof=1)` | Mean excess return / sample standard deviation, annualized; zero volatility returns 0 |
| `annualized_sortino(...)` | Mean excess return / downside-return deviation; insufficient downside observations fail closed |
| `maximum_drawdown_from_nav(nav)` | Minimum NAV/running-peak ratio minus one; returns a value ≤ 0 |
| `cagr(nav, *, periods_per_year=252)` | Compounded annual growth from an explicitly defined interval count |
| `information_coefficient(factor, forward, *, method='spearman')` | Spearman rank IC with average ties or Pearson correlation; constant inputs return 0 |
| `rebuild_unit_nav(records, *, min_valuation_coverage=0.95)` | Existing cash-flow-adjusted unit-NAV contract; deposits are not investment returns |
| `transaction_cost(turnover, *, commission_bps, slippage_bps)` | One-sided turnover × total bps / 10,000; costs must be non-zero and < 10,000 bps |
| `portfolio_turnover(prior, target)` | Half-gross-notional turnover with implicit prior and target cash reconciliation |
| `capped_weights(raw_scores, *, cap, gross_exposure)` | Non-negative capped weights plus cash; infeasible caps or zero scores fail closed |
| `convert_currency(amount, *, fx_rate)` | Native amount × positive FX rate; non-finite values fail closed |
| `total_return_from_adjusted_prices(prices)` | Consecutive returns on already adjusted positive prices |

`foundf.validation.purged_embargoed_split(dates, start, end, label_horizon_sessions=0, embargo_sessions=0)` purges training labels that reach the test boundary, drops incomplete training labels, and applies embargo only after the test interval. `assert_walk_forward_order` separately rejects any future training observations. The focused mypy gate uses the Python 3.12 reference environment; runtime CI also covers Python 3.10. `quant_strategy.kernel.aligned_beta_from_closes` is a successor beta helper using shared ISO dates and ddof=0 covariance/variance; it is not silently substituted into the legacy strategy.

## Failure behavior

Non-finite, empty, non-positive where required, infeasible, or otherwise ambiguous inputs raise `ValueError` with a stable explanation. No missing value is replaced by zero to create a plausible result. Read function-specific behavior before using these metrics for production research.

## Install

```bash
python -m pip install .
# Optional development tools:
python -m pip install '.[dev]'
# Optional benchmark adapters:
python -m pip install '.[benchmark]'
# Optional notebook support:
python -m pip install '.[notebook]'
```

Build distributions:

```bash
python -m build --wheel --sdist
```

CLI entry points after installation:

```bash
foundf-demo run
foundf-audit --root . --coverage coverage.json
foundf-benchmark --sizes smoke
```

## Examples and compatibility

- `examples/minimal_research.py` is a dependency-light numerical example.
- `examples/minimal_research.ipynb` contains the same example in notebook form.
- Existing modules under `backtest_engine`, `quant_strategy`, `portfolio_manager`, and `foundf_db` remain available for advanced/internal use, but their internal/private helpers are not promised as stable API.
- Legacy strategy and backtest behavior is preserved for reproducibility. New stable APIs do not automatically migrate old strategies.
