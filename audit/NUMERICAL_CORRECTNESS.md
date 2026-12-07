# Numerical correctness report

## Independent verification performed

The public suite now includes 13 focused mathematical tests and five property-based test functions with 40 generated cases each. Implementations are compared with manual formulas, NumPy, pandas, and the existing production contract rather than with the implementation’s own output alone.

| Area | Independent reference and result |
| --- | --- |
| Beta | Shared ISO dates only; `np.cov(..., ddof=0) / np.var(..., ddof=0)` matches manual covariance/variance and pandas ddof=0 |
| Sharpe | Mean / sample standard deviation × √252; risk-free input is explicitly per period |
| Sortino | Mean / downside-return sample standard deviation × √252; insufficient downside observations fail closed |
| Maximum drawdown | Running-peak NAV identity, including a known −50% example |
| CAGR | Total-return exponent uses the explicit number of periods per year; tests distinguish one interval from one year |
| Annualized volatility | Sample standard deviation × √252 with explicit ddof |
| Information coefficient | Spearman ranks use average ties and match pandas; Pearson is also supported |
| Unit NAV | External cash flow changes units, not investment return; matches the existing unit-NAV contract |
| Transaction cost | One-sided turnover × (commission + slippage) / 10,000 |
| Turnover | Prior and target implicit cash are reconciled before the half-gross-notional calculation |
| Factor/weight normalization | Per-asset caps, gross exposure, non-negativity, and cash identity are checked with invariants |
| Corporate actions | Adjusted price series are used for total return; split factors are explicit, not inferred |
| FX conversion | Native amount × positive FX rate; invalid amounts/rates fail closed |

## Defects found and corrected

1. **Beta ddof mismatch:** `np.cov` defaults to ddof=1 while `np.var` defaults to ddof=0, causing a factor of `N/(N−1)` inconsistency. The new aligned helper now uses ddof=0 for both numerator and denominator and matches the independent reference.
2. **Sharpe annualization:** an intermediate implementation dropped the annualization factor. The stable API now matches the manual formula, and Sortino uses the same annualization convention.
3. **Implicit prior cash:** missing prior CASH caused nonzero turnover for identical effective portfolios. The stable API now derives prior cash before turnover calculation.
4. **CAGR test assumption:** the test fixture, not the implementation, incorrectly treated one interval as one year. The expected period count is now explicit.
5. **Sortino observation gate:** one downside return is insufficient for the default ddof=1 calculation and fails closed; the reference case uses two downside returns.

These fixes affect the new stable API and the aligned beta helper. They do not silently alter historical strategy output.

## Legacy call-chain boundary

`inspect.getsource(quant_strategy.kernel.score_symbol)` confirms that the legacy path still calls `_risk_score(closes, market_returns63)` and does not call `aligned_beta_from_closes`. The aligned helper is a successor utility, not an invisible replacement. Versioned integration remains necessary, and the old implementation’s numerical behavior is preserved for reproducibility.

Synthetic tests demonstrate arithmetic and failure behavior, not market alpha, production returns, or correctness of real historical inputs. Corporate-action and FX semantics beyond these explicit formulas still require source-specific evidence.

## Reproduce

```bash
python -m pytest -q tests/test_metrics_reference.py tests/test_metrics_properties.py
python -m pytest -q tests/test_factor_kernel.py
```

The property profile runs 40 cases per property and can be increased in CI by changing the profile, not by reducing assertions or suppressing counterexamples.
