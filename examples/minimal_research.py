"""Minimal typed FoundF example using no external data or credentials."""

import json

from foundf import (
    annualized_sharpe,
    information_coefficient,
    maximum_drawdown_from_nav,
    portfolio_turnover,
    simple_returns,
    transaction_cost,
)

prices = [100.0, 101.0, 99.0, 104.0, 103.0]
returns = simple_returns(prices)
factor = [0.2, 0.4, 0.1, 0.8]
forward_returns = [0.01, -0.02, 0.03, -0.01]

result = {
    "returns": returns.tolist(),
    "annualized_sharpe": annualized_sharpe(returns),
    "maximum_drawdown": maximum_drawdown_from_nav(prices),
    "information_coefficient": information_coefficient(factor, forward_returns),
    "turnover": portfolio_turnover({"CASH": 1.0}, {"A": 0.6, "B": 0.3}),
    "cost": transaction_cost(0.5, commission_bps=2.5, slippage_bps=15.0),
}
print(json.dumps(result, indent=2))
