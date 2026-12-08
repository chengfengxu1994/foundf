from __future__ import annotations

import inspect
import math

import numpy as np
import pandas as pd
import pytest

from foundf import (
    annualized_sharpe,
    annualized_sortino,
    annualized_volatility,
    cagr,
    capped_weights,
    convert_currency,
    information_coefficient,
    maximum_drawdown_from_nav,
    portfolio_turnover,
    rebuild_unit_nav,
    total_return_from_adjusted_prices,
    transaction_cost,
)
from quant_strategy import kernel


def test_sharpe_sortino_volatility_and_cagr_match_manual_formulas():
    returns = np.array([0.01, -0.005, 0.02, -0.01])
    expected_vol = np.std(returns, ddof=1) * math.sqrt(252)
    assert annualized_volatility(returns) == pytest.approx(expected_vol)
    expected_sharpe = np.mean(returns) / np.std(returns, ddof=1) * math.sqrt(252)
    assert annualized_sharpe(returns) == pytest.approx(expected_sharpe)
    downside = returns[returns < 0]
    expected_sortino = np.mean(returns) / np.std(downside, ddof=1) * math.sqrt(252)
    assert annualized_sortino(returns) == pytest.approx(expected_sortino)
    assert cagr([1.0, 1.21], periods_per_year=1) == pytest.approx(0.21)
    assert cagr([1.0, 1.1, 1.21], periods_per_year=1) == pytest.approx(math.sqrt(1.21) - 1)


def test_drawdown_ic_nav_cost_turnover_and_fx_match_independent_references():
    assert maximum_drawdown_from_nav([1.0, 1.2, 0.6, 1.1]) == pytest.approx(-0.5)
    factor = [1.0, 2.0, 3.0, 4.0]
    forward = [1.0, 4.0, 2.0, 3.0]
    expected = pd.Series(factor).corr(pd.Series(forward), method="spearman")
    assert information_coefficient(factor, forward) == pytest.approx(expected)
    assert transaction_cost(0.5, commission_bps=2.5, slippage_bps=15.0) == pytest.approx(0.000875)
    assert portfolio_turnover({"CASH": 1.0}, {"A": 0.6, "B": 0.3}) == pytest.approx(0.9)
    assert convert_currency(46000, fx_rate=0.9) == pytest.approx(41400)


def test_cash_flow_adjusted_unit_nav_does_not_count_deposit_as_return():
    result = rebuild_unit_nav([
        {"date": "2024-01-01", "total_asset": 100, "valuation_coverage": 1},
        {"date": "2024-01-02", "total_asset": 150, "external_flow": 50, "valuation_coverage": 1},
        {"date": "2024-01-03", "total_asset": 165, "external_flow": 0, "valuation_coverage": 1},
    ])
    assert [row["unit_nav"] for row in result["snapshots"]] == [1.0, 1.0, 1.1]


def test_weight_caps_and_cash_identity_match_manual_allocation():
    result = capped_weights({"A": 1.0, "B": 2.0, "C": 3.0}, cap=0.5, gross_exposure=0.8)
    assert max(result[symbol] for symbol in ("A", "B", "C")) <= 0.5
    assert sum(result[symbol] for symbol in ("A", "B", "C")) == pytest.approx(0.8)
    assert result["CASH"] == pytest.approx(0.2)
    assert sum(result.values()) == pytest.approx(1.0)


def test_split_adjustment_and_total_return_are_explicit():
    raw_prices = np.array([10.0, 11.0, 5.5])
    split_factors = np.array([1.0, 1.0, 2.0])
    adjusted = raw_prices * split_factors
    expected = np.diff(adjusted) / adjusted[:-1]
    assert total_return_from_adjusted_prices(adjusted) == pytest.approx(expected)


def test_aligned_beta_matches_numpy_pandas_and_ddof_zero():
    asset = [("2024-01-02", 11.0), ("2024-01-03", 12.1),
             ("2024-01-04", 13.31), ("2024-01-05", 14.2)]
    benchmark = [("2024-01-02", 20.0), ("2024-01-03", 22.0),
                 ("2024-01-04", 23.1), ("2024-01-05", 24.5)]
    x = np.array([11.0, 12.1, 13.31, 14.2])
    y = np.array([20.0, 22.0, 23.1, 24.5])
    xr = np.diff(x) / x[:-1]
    yr = np.diff(y) / y[:-1]
    manual_variance = np.sum((yr - yr.mean()) ** 2) / len(yr)
    manual_covariance = np.sum((xr - xr.mean()) * (yr - yr.mean())) / len(yr)
    pandas_variance = pd.Series(yr).var(ddof=0)
    pandas_covariance = pd.Series(xr).cov(pd.Series(yr), ddof=0)
    expected = manual_covariance / manual_variance
    assert expected == pytest.approx(pandas_covariance / pandas_variance)
    assert kernel.aligned_beta_from_closes(asset, benchmark) == pytest.approx(expected)


def test_legacy_call_chain_is_unchanged_and_misalignment_changes_beta():
    source = inspect.getsource(kernel.score_symbol)
    assert "_risk_score(closes, market_returns63)" in source
    assert "aligned_beta_from_closes" not in source
    asset = [("2024-01-01", 10.0), ("2024-01-02", 11.0),
             ("2024-01-03", 12.1), ("2024-01-04", 13.31), ("2024-01-05", 14.2)]
    benchmark = [("2024-01-02", 20.0), ("2024-01-03", 22.0),
                 ("2024-01-04", 23.1), ("2024-01-05", 24.5), ("2024-01-06", 26.4)]
    aligned = kernel.aligned_beta_from_closes(asset, benchmark)
    legacy_asset_returns = np.diff([10.0, 11.0, 12.1, 13.31, 14.2]) / np.array([10.0, 11.0, 12.1, 13.31])[:4]
    legacy_benchmark_returns = np.diff([20.0, 22.0, 23.1, 24.5, 26.4]) / np.array([20.0, 22.0, 23.1, 24.5])[:4]
    legacy = np.cov(legacy_asset_returns, legacy_benchmark_returns)[0, 1] / np.var(legacy_benchmark_returns)
    assert aligned != pytest.approx(legacy)


def test_invalid_inputs_fail_closed():
    with pytest.raises(ValueError):
        annualized_volatility([float("nan"), 0.0])
    with pytest.raises(ValueError):
        portfolio_turnover({}, {"A": -0.1})
    with pytest.raises(ValueError):
        capped_weights({"A": 0.0}, cap=0.5, gross_exposure=0.8)
    with pytest.raises(ValueError):
        capped_weights({"A": 1.0, "B": 2.0}, cap=0.1, gross_exposure=0.8)
    with pytest.raises(ValueError):
        annualized_sortino([0.01, -0.01, 0.02], ddof=1)
    with pytest.raises(ValueError):
        convert_currency(100, fx_rate=0)


def test_qlib_metric_reference_preserves_distinct_return_conventions():
    pytest.importorskip("qlib")
    from qlib.contrib.evaluate import risk_analysis

    returns = pd.Series([0.01, -0.005, 0.02, -0.01])
    arithmetic = risk_analysis(returns, N=252, freq=None, mode="sum")
    compounded = risk_analysis(returns, N=252, freq=None, mode="product")
    nav = np.r_[1.0, (1.0 + returns).cumprod().to_numpy()]
    assert arithmetic.loc["information_ratio", "risk"] == pytest.approx(
        annualized_sharpe(returns)
    )
    assert arithmetic.loc["annualized_return", "risk"] == pytest.approx(
        returns.mean() * 252
    )
    assert compounded.loc["annualized_return", "risk"] == pytest.approx(
        cagr(nav, periods_per_year=252)
    )
    assert compounded.loc["max_drawdown", "risk"] == pytest.approx(
        maximum_drawdown_from_nav(nav)
    )
    initial_loss = risk_analysis(
        pd.Series([-0.10, 0.01]), N=252, freq=None, mode="product",
    )
    assert initial_loss.loc["max_drawdown", "risk"] == 0.0
    assert maximum_drawdown_from_nav([1.0, 0.9, 0.909]) == pytest.approx(-0.10)
