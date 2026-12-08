from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings, strategies as st

from foundf import (
    annualized_volatility,
    cagr,
    capped_weights,
    information_coefficient,
    maximum_drawdown_from_nav,
    portfolio_turnover,
)
from quant_strategy.kernel import aligned_beta_from_closes

settings.register_profile("ci", max_examples=40, deadline=None)
settings.load_profile("ci")

prices = st.lists(st.floats(min_value=0.1, max_value=1000, allow_nan=False), min_size=3, max_size=80)
weights = st.dictionaries(
    st.sampled_from(["A", "B", "C", "D"]),
    st.floats(min_value=0.0, max_value=0.7, allow_nan=False),
    min_size=1,
    max_size=4,
).filter(lambda value: sum(value.values()) <= 1.0)


@given(prices)
def test_nav_metrics_obey_bounds(values):
    assert maximum_drawdown_from_nav(values) <= 0
    assert cagr(values, periods_per_year=1) > -1
    assert annualized_volatility(np.diff(values) / np.asarray(values[:-1])) >= 0


@given(weights)
def test_turnover_is_zero_for_identical_weights_and_symmetric(values):
    assert portfolio_turnover(values, values) == 0
    other = dict(values)
    other["CASH"] = 0.0
    forward = portfolio_turnover(values, other)
    backward = portfolio_turnover(other, values)
    assert forward == pytest.approx(backward)
    assert forward >= 0


@given(st.lists(st.floats(min_value=0.01, max_value=100, allow_nan=False), min_size=2, max_size=8))
def test_capped_weights_preserve_constraints(raw):
    symbols = [f"S{index}" for index in range(len(raw))]
    exposure = 0.8
    cap = exposure / len(raw)
    result = capped_weights(dict(zip(symbols, raw)), cap=cap, gross_exposure=exposure)
    equities = [result[symbol] for symbol in symbols]
    assert all(0 <= value <= cap + 1e-9 for value in equities)
    assert sum(equities) <= exposure + 1e-9
    assert result["CASH"] >= 0
    assert sum(result.values()) == pytest.approx(1.0)


@given(st.lists(st.floats(min_value=-100, max_value=100, allow_nan=False), min_size=5, max_size=30))
def test_ic_matches_pandas_when_both_series_vary(values):
    if len(set(values)) < 2:
        return
    factor = np.asarray(values)
    forward = values[::-1]
    if len(set(forward)) < 2:
        return
    expected = pd.Series(factor).corr(pd.Series(forward), method="spearman")
    assert information_coefficient(factor, forward) == pytest.approx(expected)


@given(st.lists(st.floats(min_value=1, max_value=1000, allow_nan=False), min_size=10, max_size=20))
def test_beta_matches_manual_ddof_zero_reference(values):
    if np.std(values) == 0:
        return
    benchmark = values[::-1]
    asset = values
    x = np.diff(asset) / asset[:-1]
    y = np.diff(benchmark) / benchmark[:-1]
    if np.var(y) <= 1e-12:
        return
    expected = np.sum((x - x.mean()) * (y - y.mean())) / len(y) / (np.sum((y - y.mean()) ** 2) / len(y))
    asset_rows = [(f"2024-01-{index:02d}", float(value)) for index, value in enumerate(asset, start=1)]
    benchmark_rows = [(f"2024-01-{index:02d}", float(value)) for index, value in enumerate(benchmark, start=1)]
    assert aligned_beta_from_closes(asset_rows, benchmark_rows) == pytest.approx(expected)
