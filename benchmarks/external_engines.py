"""Optional VectorBT and Backtesting.py adapters for the benchmark contract."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from .foundf_adapter import AdapterResult, run_backtest


def _shared_orders(
    open_prices: pd.DataFrame,
    close_prices: pd.DataFrame,
    target_weights: pd.DataFrame,
    rebalance: pd.Series,
    initial_cash: float,
    cost_bps: float,
    orders: pd.DataFrame | None,
) -> pd.DataFrame:
    if orders is not None:
        if not orders.index.equals(close_prices.index) or not orders.columns.equals(close_prices.columns):
            raise ValueError("order and close price axes must match")
        return orders
    result = run_backtest(
        open_prices,
        close_prices,
        target_weights,
        rebalance,
        initial_cash=initial_cash,
        cost_bps=cost_bps,
    )
    if result.orders is None:  # pragma: no cover - defensive contract check
        raise ValueError("the shared benchmark order ledger is missing")
    return result.orders


def run_vectorbt(
    open_prices: pd.DataFrame,
    close_prices: pd.DataFrame,
    target_weights: pd.DataFrame,
    rebalance: pd.Series,
    *,
    initial_cash: float = 100_000.0,
    cost_bps: float = 17.5,
    orders: pd.DataFrame | None = None,
) -> AdapterResult:
    import vectorbt as vbt

    orders = _shared_orders(
        open_prices, close_prices, target_weights, rebalance, initial_cash, cost_bps, orders,
    )
    portfolio = vbt.Portfolio.from_orders(
        close=close_prices,
        size=orders,
        size_type="amount",
        direction="both",
        price=open_prices,
        fees=cost_bps / 10_000.0,
        init_cash=initial_cash,
        cash_sharing=True,
        group_by=np.zeros(close_prices.shape[1], dtype=int),
        call_seq="auto",
        allow_partial=False,
        raise_reject=True,
        freq="D",
    )
    costs = pd.Series(0.0, index=close_prices.index, name="cost")
    turnover = pd.Series(0.0, index=close_prices.index, name="turnover")
    for record in portfolio.orders.records_arr:
        day = close_prices.index[int(record["idx"])]
        costs.loc[day] += float(record["fees"])
    value = portfolio.value()
    return AdapterResult(
        nav=value.rename("nav"),
        turnover=turnover,
        costs=costs,
        target_weights=target_weights,
        orders=orders,
    )


def run_backtesting_py(
    open_prices: pd.DataFrame,
    close_prices: pd.DataFrame,
    target_weights: pd.DataFrame,
    rebalance: pd.Series,
    *,
    initial_cash: float = 100_000.0,
    cost_bps: float = 17.5,
    orders: pd.DataFrame | None = None,
) -> AdapterResult:
    if close_prices.shape[1] != 1:
        raise ValueError("Backtesting.py adapter supports one instrument per Backtest")
    from backtesting import Backtest, Strategy

    orders = _shared_orders(
        open_prices, close_prices, target_weights, rebalance, initial_cash, cost_bps, orders,
    )
    frame = pd.DataFrame({
        "Open": open_prices.iloc[:, 0],
        "High": pd.concat([open_prices.iloc[:, 0], close_prices.iloc[:, 0]], axis=1).max(axis=1),
        "Low": pd.concat([open_prices.iloc[:, 0], close_prices.iloc[:, 0]], axis=1).min(axis=1),
        "Close": close_prices.iloc[:, 0],
        "Volume": 1_000_000,
    })

    class SignalStrategy(Strategy):
        def init(self):
            pass

        def next(self):
            execution_index = len(self.data)
            if execution_index >= len(orders):
                return
            order = float(orders.iloc[execution_index, 0])
            if not np.isfinite(order) or order == 0:
                return
            quantity = int(order)
            if quantity != order:
                raise ValueError("Backtesting.py requires whole-share orders")
            if quantity > 0:
                self.buy(size=quantity)
            else:
                position_size = int(self.position.size)
                if position_size <= 0 or abs(quantity) > position_size:
                    raise ValueError("shared orders cannot create a short position")
                self.position.close(portion=abs(quantity) / position_size)

    backtest = Backtest(
        frame,
        SignalStrategy,
        cash=initial_cash,
        commission=cost_bps / 10_000.0,
        trade_on_close=False,
        exclusive_orders=True,
        finalize_trades=False,
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = backtest.run()
    rejected = [str(item.message) for item in caught if "Broker canceled" in str(item.message)]
    if rejected:
        raise RuntimeError(
            f"BACKTESTING_ORDER_REJECTED: {len(rejected)} order(s); first={rejected[0]}"
        )
    equity = result._equity_curve["Equity"].copy()
    equity.index = close_prices.index
    costs = pd.Series(0.0, index=close_prices.index, name="cost")
    for trade in result._strategy.trades:
        costs.iloc[int(trade.entry_bar)] += abs(float(trade.size)) * float(trade.entry_price) * cost_bps / 10_000.0
    for trade in result._trades.itertuples():
        costs.iloc[int(trade.EntryBar)] += abs(float(trade.Size)) * float(trade.EntryPrice) * cost_bps / 10_000.0
        costs.iloc[int(trade.ExitBar)] += abs(float(trade.Size)) * float(trade.ExitPrice) * cost_bps / 10_000.0
    return AdapterResult(
        nav=equity.rename("nav"),
        turnover=pd.Series(np.nan, index=close_prices.index, name="turnover"),
        costs=costs,
        target_weights=target_weights,
        orders=orders,
    )
