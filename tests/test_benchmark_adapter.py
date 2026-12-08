from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from benchmarks.foundf_adapter import (
    buy_and_hold,
    monthly_equal_weight,
    multifactor_weights,
    run_backtest,
)


def frame(values, columns=("A",)):
    index = pd.bdate_range("2024-01-01", periods=len(values))
    return pd.DataFrame(values, index=index, columns=columns)


def test_buy_hold_executes_at_second_open_with_nonzero_cost():
    close = frame([100.0, 110.0, 121.0])
    weights, rebalance = buy_and_hold(close)
    result = run_backtest(close, close, weights, rebalance)
    assert result.nav.iloc[0] == 100_000
    shares = np.floor(100_000.0 / (1.0 + 17.5 / 10_000.0) / 121.0)
    notional = shares * 121.0
    expected_cost = notional * 17.5 / 10_000.0
    expected_nav = 100_000.0 - expected_cost
    assert result.turnover.iloc[2] == pytest.approx(notional / 100_000.0, abs=1e-9)
    assert result.costs.iloc[2] == pytest.approx(expected_cost, abs=1e-6)
    assert result.nav.iloc[2] == pytest.approx(expected_nav, abs=1e-6)
    assert result.nav.iloc[-1] == pytest.approx(expected_nav, abs=1e-6)
    assert result.orders is not None
    assert result.orders.iloc[2, 0] == shares


def test_monthly_equal_weight_starts_with_equal_positions_next_open():
    close = frame([[100.0, 50.0], [110.0, 55.0], [121.0, 60.5]], columns=("A", "B"))
    weights, rebalance = monthly_equal_weight(close)
    result = run_backtest(close, close, weights, rebalance)
    post_cost_nav = 100_000.0 / (1.0 + 17.5 / 10_000.0)
    shares_a = np.floor(post_cost_nav * 0.5 / 121.0)
    shares_b = np.floor(post_cost_nav * 0.5 / 60.5)
    notional = shares_a * 121.0 + shares_b * 60.5
    expected_cost = notional * 17.5 / 10_000.0
    assert result.nav.iloc[2] == pytest.approx(100_000.0 - expected_cost, abs=1e-6)
    assert result.costs.iloc[2] == pytest.approx(expected_cost, abs=1e-6)
    assert result.turnover.iloc[2] == pytest.approx(notional / 100_000.0, abs=1e-9)


def test_missing_or_invalid_inputs_fail_closed():
    close = frame([100.0, np.nan, 110.0])
    weights, rebalance = buy_and_hold(close)
    with pytest.raises(ValueError, match="missing prices"):
        run_backtest(close, close, weights, rebalance)
    bad_weights = weights * 2
    with pytest.raises(ValueError, match="gross exposure"):
        run_backtest(close.fillna(100), close.fillna(100), bad_weights, rebalance)


def test_multifactor_history_does_not_change_when_future_prices_change():
    close = pd.DataFrame({
        "A": np.linspace(10, 30, 160),
        "B": np.linspace(20, 15, 160),
    }, index=pd.bdate_range("2023-01-01", periods=160))
    first, _ = multifactor_weights(close, top_n=2)
    day = close.index[140]
    before = first.loc[day].copy()
    modified = close.copy()
    modified.iloc[150:, :] *= 10.0
    second, _ = multifactor_weights(modified, top_n=2)
    pd.testing.assert_series_equal(before, second.loc[day])
    assert (first.sum(axis=1) <= 1.0 + 1e-9).all()
    assert (first >= 0).all().all()


def test_vectorbt_executes_identical_share_orders_and_costs():
    pytest.importorskip("vectorbt")
    from benchmarks.external_engines import run_vectorbt

    close = pd.DataFrame({
        "A": np.linspace(100.0, 140.0, 70),
        "B": np.linspace(100.0, 80.0, 70),
    }, index=pd.bdate_range("2023-01-01", periods=70))
    weights, rebalance = monthly_equal_weight(close)
    expected = run_backtest(close, close, weights, rebalance)
    actual = run_vectorbt(
        close, close, weights, rebalance, orders=expected.orders,
    )
    np.testing.assert_allclose(actual.nav, expected.nav, atol=1e-6, rtol=0)
    assert actual.costs.sum() == pytest.approx(expected.costs.sum(), abs=1e-6)
    assert (actual.nav > 0).all()


def test_backtesting_py_executes_identical_share_orders_and_costs():
    pytest.importorskip("backtesting")
    from benchmarks.external_engines import run_backtesting_py

    close = frame([100.0, 110.0, 121.0])
    weights, rebalance = buy_and_hold(close)
    expected = run_backtest(close, close, weights, rebalance)
    actual = run_backtesting_py(
        close, close, weights, rebalance, orders=expected.orders,
    )
    np.testing.assert_allclose(actual.nav, expected.nav, atol=1e-6, rtol=0)
    assert actual.costs.sum() == pytest.approx(expected.costs.sum(), abs=1e-6)


def test_benchmark_rejects_ambiguous_axes_weights_and_execution_inputs():
    close = frame([100.0, 110.0, 121.0])
    weights, rebalance = buy_and_hold(close)
    with pytest.raises(ValueError, match="weights must be finite"):
        run_backtest(close, close, weights.mask(weights == 1), rebalance)
    with pytest.raises(ValueError, match="prices must be finite"):
        run_backtest(close, close * float("inf"), weights, rebalance)
    with pytest.raises(ValueError, match="invalid initial cash"):
        run_backtest(close, close, weights, rebalance, initial_cash=float("nan"))
    with pytest.raises(ValueError, match="boolean series"):
        run_backtest(close, close, weights, rebalance.astype(int))
    duplicated = close.copy()
    duplicated.index = [close.index[0], close.index[0], close.index[-1]]
    duplicated_weights = weights.copy()
    duplicated_weights.index = duplicated.index
    with pytest.raises(ValueError, match="increasing and unique"):
        run_backtest(duplicated, duplicated, duplicated_weights, rebalance)


def test_cross_engine_gap_open_and_moving_average_orders_remain_feasible():
    pytest.importorskip("vectorbt")
    pytest.importorskip("backtesting")
    from benchmarks.external_engines import run_backtesting_py, run_vectorbt
    from benchmarks.foundf_adapter import moving_average_crossover
    from benchmarks.run_benchmark import synthetic_prices

    open_prices, close_prices = synthetic_prices(1, 400)
    weights, rebalance = moving_average_crossover(close_prices)
    expected = run_backtest(open_prices, close_prices, weights, rebalance)
    for actual in (
        run_vectorbt(open_prices, close_prices, weights, rebalance, orders=expected.orders),
        run_backtesting_py(open_prices, close_prices, weights, rebalance, orders=expected.orders),
    ):
        np.testing.assert_allclose(actual.nav, expected.nav, atol=1e-6, rtol=0)
        assert actual.costs.sum() == pytest.approx(expected.costs.sum(), abs=1e-6)
