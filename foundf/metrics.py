"""Typed, dependency-light financial metrics with explicit fail-closed inputs."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

import numpy as np
from scipy.stats import rankdata

from backtest_engine.v2 import _turnover
from quant_strategy.kernel import _capped_normalize

NumericSeries = Sequence[float] | np.ndarray


def _array(values: NumericSeries, *, positive: bool = False) -> np.ndarray:
    result = np.asarray(values, dtype=float)
    if result.ndim != 1 or result.size == 0 or not np.all(np.isfinite(result)):
        raise ValueError("values must be a non-empty one-dimensional finite series")
    if positive and (result <= 0).any():
        raise ValueError("values must be strictly positive")
    return result


def simple_returns(prices: NumericSeries) -> np.ndarray:
    values = _array(prices, positive=True)
    if values.size < 2:
        raise ValueError("at least two prices are required")
    return np.diff(values) / values[:-1]


def annualized_volatility(
    returns: NumericSeries, *, periods_per_year: int = 252, ddof: int = 1
) -> float:
    values = _array(returns)
    if values.size < 2:
        raise ValueError("at least two returns are required")
    if periods_per_year <= 0 or ddof < 0 or values.size <= ddof:
        raise ValueError("invalid annualization or ddof setting")
    return float(np.std(values, ddof=ddof) * math.sqrt(periods_per_year))


def annualized_sharpe(
    returns: NumericSeries,
    *,
    risk_free_rate_per_period: float = 0.0,
    periods_per_year: int = 252,
    ddof: int = 1,
) -> float:
    values = _array(returns) - float(risk_free_rate_per_period)
    if not math.isfinite(risk_free_rate_per_period):
        raise ValueError("risk-free rate must be finite")
    deviation = annualized_volatility(values, periods_per_year=periods_per_year, ddof=ddof)
    if deviation == 0:
        return 0.0
    return float(np.mean(values) * periods_per_year / deviation)


def annualized_sortino(
    returns: NumericSeries,
    *,
    risk_free_rate_per_period: float = 0.0,
    periods_per_year: int = 252,
    ddof: int = 1,
) -> float:
    values = _array(returns) - float(risk_free_rate_per_period)
    if not math.isfinite(risk_free_rate_per_period):
        raise ValueError("risk-free rate must be finite")
    if values.size < 2 or values.size <= ddof:
        raise ValueError("not enough returns for downside deviation")
    downside = values[values < 0]
    if downside.size and downside.size <= ddof:
        raise ValueError("not enough downside returns for the requested ddof")
    if downside.size == 0:
        mean = float(np.mean(values))
        return math.inf if mean > 0 else 0.0
    downside_deviation = float(np.std(downside, ddof=ddof) * math.sqrt(periods_per_year))
    if downside_deviation == 0:
        return 0.0
    return float(np.mean(values) * periods_per_year / downside_deviation)


def maximum_drawdown_from_nav(nav: NumericSeries) -> float:
    values = _array(nav, positive=True)
    peaks = np.maximum.accumulate(values)
    return float(np.min(values / peaks - 1.0))


def cagr(nav: NumericSeries, *, periods_per_year: int = 252) -> float:
    values = _array(nav, positive=True)
    if values.size < 2 or periods_per_year <= 0:
        raise ValueError("at least two NAV points and a positive period count are required")
    total_return = values[-1] / values[0]
    return float(total_return ** (periods_per_year / (values.size - 1)) - 1.0)


def information_coefficient(
    factor_values: NumericSeries,
    forward_returns: NumericSeries,
    *,
    method: str = "spearman",
) -> float:
    factor = _array(factor_values)
    forward = _array(forward_returns)
    if factor.size != forward.size or factor.size < 2:
        raise ValueError("factor and forward-return series must have equal length >= 2")
    if method == "spearman":
        factor = rankdata(factor, method="average")
        forward = rankdata(forward, method="average")
    elif method != "pearson":
        raise ValueError("method must be 'spearman' or 'pearson'")
    if np.std(factor) == 0 or np.std(forward) == 0:
        return 0.0
    return float(np.corrcoef(factor, forward)[0, 1])


def transaction_cost(
    turnover: float, *, commission_bps: float, slippage_bps: float
) -> float:
    values = (float(turnover), float(commission_bps), float(slippage_bps))
    if any(not math.isfinite(value) or value < 0 for value in values):
        raise ValueError("turnover and costs must be finite and non-negative")
    total_bps = commission_bps + slippage_bps
    if total_bps <= 0 or total_bps >= 10_000:
        raise ValueError("total cost must be > 0 and < 10,000 bps")
    return float(turnover * total_bps / 10_000.0)


def portfolio_turnover(
    prior_weights: Mapping[str, float], target_weights: Mapping[str, float]
) -> float:
    for weights in (prior_weights, target_weights):
        values = np.asarray(list(weights.values()), dtype=float)
        if not np.all(np.isfinite(values)) or np.any(values < 0) or values.sum() > 1.0 + 1e-9:
            raise ValueError("weights must be finite, non-negative and have gross exposure <= 1")
    prior = dict(prior_weights)
    prior["CASH"] = max(0.0, 1.0 - sum(
        value for symbol, value in prior.items() if symbol != "CASH"
    ))
    return _turnover(prior, target_weights)


def capped_weights(
    raw_scores: Mapping[str, float], *, cap: float, gross_exposure: float
) -> dict[str, float]:
    if not raw_scores or not 0 < gross_exposure <= 1 or cap <= 0:
        raise ValueError("weights require assets, cap > 0 and 0 < gross exposure <= 1")
    symbols = sorted(raw_scores)
    if cap * len(symbols) < gross_exposure - 1e-10:
        raise ValueError("cap is infeasible for the requested gross exposure")
    raw = np.asarray([raw_scores[symbol] for symbol in symbols], dtype=float)
    if not np.all(np.isfinite(raw)) or np.any(raw < 0) or raw.sum() <= 0:
        raise ValueError("raw scores must be finite, non-negative and have positive sum")
    target = _capped_normalize(raw, cap, gross_exposure)
    result = {symbol: float(weight) for symbol, weight in zip(symbols, target)}
    result["CASH"] = round(max(0.0, 1.0 - sum(result.values())), 6)
    return result


def convert_currency(amount: float, *, fx_rate: float) -> float:
    if not math.isfinite(amount) or not math.isfinite(fx_rate) or fx_rate <= 0:
        raise ValueError("amount must be finite and fx_rate must be positive")
    return float(amount * fx_rate)


def total_return_from_adjusted_prices(prices: NumericSeries) -> np.ndarray:
    return simple_returns(prices)
