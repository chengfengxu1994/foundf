"""FoundF's stable, typed public research API."""

from portfolio_manager.portfolio_performance import rebuild_unit_nav

from .metrics import (
    annualized_sharpe,
    annualized_sortino,
    annualized_volatility,
    cagr,
    capped_weights,
    convert_currency,
    information_coefficient,
    maximum_drawdown_from_nav,
    portfolio_turnover,
    simple_returns,
    total_return_from_adjusted_prices,
    transaction_cost,
)

__version__ = "0.1.0a1"

__all__ = [
    "__version__",
    "annualized_sharpe",
    "annualized_sortino",
    "annualized_volatility",
    "cagr",
    "capped_weights",
    "convert_currency",
    "information_coefficient",
    "maximum_drawdown_from_nav",
    "portfolio_turnover",
    "rebuild_unit_nav",
    "simple_returns",
    "total_return_from_adjusted_prices",
    "transaction_cost",
]
