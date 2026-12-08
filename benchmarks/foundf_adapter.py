"""Small, explicit benchmark adapter; it does not replace production backtests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from quant_strategy import FactorConfig, kernel


@dataclass
class AdapterResult:
    nav: pd.Series
    turnover: pd.Series
    costs: pd.Series
    target_weights: pd.DataFrame
    orders: pd.DataFrame | None = None


def _post_cost_targets(
    current_values: np.ndarray,
    target_weights: np.ndarray,
    open_prices: np.ndarray,
    execution_nav: float,
    cost_rate: float,
) -> tuple[np.ndarray, float, np.ndarray]:
    cash_reserve = max(1e-8, execution_nav * 1e-12)
    low = 0.0
    high = execution_nav
    for _ in range(80):
        post_cost_nav = (low + high) / 2.0
        target_values = post_cost_nav * target_weights
        traded_notional = float(np.abs(target_values - current_values).sum())
        balance = post_cost_nav + cost_rate * traded_notional - (execution_nav - cash_reserve)
        if balance > 0:
            high = post_cost_nav
        else:
            low = post_cost_nav
    target_shares = np.floor(low * target_weights / open_prices)
    target_values = target_shares * open_prices
    cost = float(np.abs(target_values - current_values).sum()) * cost_rate
    return target_values, cost, target_shares


def run_backtest(
    open_prices: pd.DataFrame,
    close_prices: pd.DataFrame,
    target_weights: pd.DataFrame,
    rebalance: pd.Series | None = None,
    *,
    cost_bps: float = 17.5,
    initial_cash: float = 100_000.0,
) -> AdapterResult:
    if not open_prices.index.equals(close_prices.index) or not open_prices.columns.equals(close_prices.columns):
        raise ValueError("open and close price axes must match")
    if not target_weights.index.equals(close_prices.index) or not target_weights.columns.equals(close_prices.columns):
        raise ValueError("weight and close price axes must match")
    if not np.isfinite(initial_cash) or initial_cash <= 0 or not 0 <= cost_bps < 10_000:
        raise ValueError("invalid initial cash or cost model")
    if len(close_prices) == 0 or not close_prices.index.is_monotonic_increasing or not close_prices.index.is_unique:
        raise ValueError("price dates must be non-empty, increasing and unique")
    if open_prices.isna().any().any() or close_prices.isna().any().any():
        raise ValueError("missing prices are not silently filled")
    if not np.isfinite(open_prices.to_numpy(dtype=float)).all() or not np.isfinite(close_prices.to_numpy(dtype=float)).all():
        raise ValueError("prices must be finite")
    if (open_prices <= 0).any().any() or (close_prices <= 0).any().any():
        raise ValueError("prices must be positive")
    if not np.isfinite(target_weights.to_numpy(dtype=float)).all():
        raise ValueError("weights must be finite")
    if (target_weights < 0).any().any() or (target_weights.sum(axis=1) > 1.0 + 1e-9).any():
        raise ValueError("weights must be non-negative and gross exposure <= 1")
    if rebalance is None:
        rebalance = pd.Series(False, index=close_prices.index)
        if len(rebalance) > 1:
            rebalance.iloc[1] = True
    if not rebalance.index.equals(close_prices.index) or not pd.api.types.is_bool_dtype(rebalance.dtype):
        raise ValueError("rebalance must be a boolean series matching price dates")

    cash = float(initial_cash)
    positions = pd.Series(0.0, index=close_prices.columns)
    nav_values = []
    turnovers = []
    costs = []
    orders = pd.DataFrame(np.nan, index=close_prices.index, columns=close_prices.columns)
    for index, day in enumerate(close_prices.index):
        open_row = open_prices.loc[day]
        if rebalance.iloc[index]:
            targets = target_weights.shift(1).loc[day].fillna(0.0)
            current_values = positions * open_row
            execution_nav = cash + float(current_values.sum())
            previous_close_nav = float(nav_values[-1]) if nav_values else float(initial_cash)
            sizing_nav = min(previous_close_nav, execution_nav)
            target_values, cost, target_shares = _post_cost_targets(
                current_values.to_numpy(dtype=float),
                targets.to_numpy(dtype=float),
                open_row.to_numpy(dtype=float),
                sizing_nav,
                cost_bps / 10_000.0,
            )
            asset_change = float(np.abs(target_values - current_values.to_numpy()).sum())
            cash_change = abs(float(current_values.sum() - target_values.sum()))
            turnover = 0.5 * (asset_change + cash_change) / execution_nav
            orders.loc[day] = target_shares - positions.to_numpy()
            positions = pd.Series(target_shares, index=close_prices.columns)
            cash = execution_nav - cost - float(target_values.sum())
            if cash < -1e-7:
                raise ValueError("cash-constrained whole-share execution produced negative cash")
        else:
            turnover = 0.0
            cost = 0.0
        nav_after = cash + float((positions * close_prices.loc[day]).sum())
        nav_values.append(nav_after)
        turnovers.append(turnover)
        costs.append(cost)
    return AdapterResult(
        nav=pd.Series(nav_values, index=close_prices.index, name="nav"),
        turnover=pd.Series(turnovers, index=close_prices.index, name="turnover"),
        costs=pd.Series(costs, index=close_prices.index, name="cost"),
        target_weights=target_weights,
        orders=orders,
    )


def buy_and_hold(close: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    weights = pd.DataFrame(1.0, index=close.index, columns=close.columns)
    rebalance = pd.Series(False, index=close.index)
    if len(rebalance) > 2:
        rebalance.iloc[2] = True
    return weights, rebalance


def moving_average_crossover(close: pd.DataFrame, fast: int = 20, slow: int = 50) -> tuple[pd.DataFrame, pd.Series]:
    if close.shape[1] != 1:
        raise ValueError("moving-average crossover is a single-asset scenario")
    short_average = close.iloc[:, 0].rolling(fast).mean()
    long_average = close.iloc[:, 0].rolling(slow).mean()
    weights = (short_average > long_average).astype(float).to_frame()
    weights.columns = close.columns
    rebalance = weights.iloc[:, 0].ne(weights.iloc[:, 0].shift()).fillna(True)
    rebalance.iloc[:slow] = False
    if len(rebalance) > slow:
        rebalance.iloc[slow] = weights.iloc[slow, 0] > 0
    return weights, rebalance


def monthly_equal_weight(close: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    weights = pd.DataFrame(1.0 / close.shape[1], index=close.index, columns=close.columns)
    periods = pd.Series(close.index.to_period("M"), index=close.index)
    rebalance = periods.ne(periods.shift()).fillna(True)
    if len(rebalance) > 2:
        rebalance.iloc[2] = True
    return weights, rebalance


def multifactor_weights(close: pd.DataFrame, top_n: int = 5) -> tuple[pd.DataFrame, pd.Series]:
    config = FactorConfig(top_n=top_n)
    weights = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    rebalance = pd.Series(close.index.to_period("M"), index=close.index)
    rebalance = rebalance.ne(rebalance.shift()).fillna(True)
    if len(rebalance) > 2:
        rebalance.iloc[2] = True
    dates = list(close.index[rebalance])
    for day in dates:
        position = close.index.get_loc(day)
        if position < config.min_history:
            continue
        history = close.iloc[:position]
        factors = {}
        returns63 = {}
        scored = {}
        for symbol in close.columns:
            values = history[symbol].to_numpy(dtype=float)
            if not np.all(np.isfinite(values)) or np.any(values <= 0):
                continue
            scored[symbol] = kernel.score_symbol(values, None, None, config)
            factors[symbol] = scored[symbol][0]
            recent = values[-63:]
            returns63[symbol] = np.diff(recent) / recent[:-1]
        if not factors:
            continue
        raw_scores = kernel.cross_sectional_scores(factors, config)
        result = kernel.weights_from_scores(
            raw_scores, factors, returns63, config,
            value_source=kernel.build_value_source_counter(scored),
        )
        for symbol, weight in result["weights"].items():
            if symbol != "CASH":
                weights.loc[day, symbol] = weight
    return weights, rebalance


def walk_forward_monthly(close: pd.DataFrame, top_n: int = 5) -> AdapterResult:
    weights, rebalance = multifactor_weights(close, top_n=top_n)
    open_prices = close.pct_change().fillna(0.0).add(1.0).multiply(close.shift(1)).fillna(close.iloc[0])
    return run_backtest(open_prices, close, weights, rebalance)
