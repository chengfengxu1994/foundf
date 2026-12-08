import pytest

from portfolio_manager.concentration_guard import (
    ConcentrationGuard,
    ConcentrationPolicy,
    DrawdownGuard,
)
from portfolio_manager.portfolio_performance import (
    calculate_performance,
    modified_dietz_return,
    rebuild_unit_nav,
)


def test_external_cash_flow_does_not_create_investment_return():
    result = rebuild_unit_nav(
        [
            {"date": "2024-01-01", "total_asset": 100, "valuation_coverage": 1},
            {"date": "2024-01-02", "total_asset": 150, "external_flow": 50, "valuation_coverage": 1},
            {"date": "2024-01-03", "total_asset": 165, "external_flow": 0, "valuation_coverage": 1},
        ]
    )
    assert [row["unit_nav"] for row in result["snapshots"]] == [1.0, 1.0, 1.1]
    assert result["method"] == "CASH_FLOW_ADJUSTED_UNIT_NAV_TWR"


def test_untrusted_or_duplicate_nav_history_is_rejected():
    with pytest.raises(ValueError, match="untrusted"):
        rebuild_unit_nav([{"date": "2024-01-01", "total_asset": 100, "valuation_coverage": 0.5}])
    with pytest.raises(ValueError, match="unique"):
        rebuild_unit_nav([
            {"date": "2024-01-01", "total_asset": 100, "valuation_coverage": 1},
            {"date": "2024-01-01", "total_asset": 100, "valuation_coverage": 1},
        ])


def test_performance_drawdown_and_benchmark_alignment():
    snapshots = [{"unit_nav": value} for value in (1.0, 1.01, 0.99, 1.02)]
    result = calculate_performance(
        snapshots,
        benchmark_levels={"A": [100, 101, 100, 102], "B": [100, 100.1, 100.2, 100.3]},
        benchmark_weights={"A": 0.4, "B": 0.6},
    )
    assert result["status"] == "READY"
    assert result["total_return"] == pytest.approx(0.02)
    assert result["max_drawdown"] < 0
    assert result["benchmark"]["tracking_error"] > 0
    assert calculate_performance([{"unit_nav": 1.0}])["status"] == "DATA_BUILDING"


def test_modified_dietz_uses_time_weighted_flow():
    assert modified_dietz_return(100, 160, [{"amount": 50, "weight": 0.5}]) == pytest.approx(0.08)


def policy():
    return ConcentrationPolicy.from_mapping({
        "max_single_position": 0.10,
        "max_sector_weight": 0.25,
        "max_unknown_sector_weight": 0.05,
        "warning_ratio": 0.8,
        "drawdown_tiers": [{"threshold": 0.1, "level": "reduce", "risk_budget_multiplier": 0.5}],
    })


def test_concentration_and_drawdown_guards_fail_closed():
    guard = ConcentrationGuard(policy())
    holdings = [
        {"symbol": "TECH", "sector": "TECHNOLOGY", "market_value": 30},
        {"symbol": "BOND", "sector": "BOND", "market_value": 10},
    ]
    result = guard.assess(holdings, cash=60)
    assert result["hard_limit_breached"] is True
    assert {alert["type"] for alert in result["alerts"]} >= {"SINGLE_POSITION_LIMIT", "SECTOR_LIMIT"}
    assert guard.pre_trade_check(holdings, "TECH", proposed_weight=0.01)["verdict"] == "BLOCK"
    drawdown = DrawdownGuard(policy()).assess([1.0, 1.1, 0.95])
    assert drawdown["status"] == "REDUCE"
    assert drawdown["allow_new_risk"] is False
    assert DrawdownGuard(policy()).assess([])["allow_new_risk"] is False
