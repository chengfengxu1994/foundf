from __future__ import annotations

import json

from portfolio_manager.long_term_strategy import (
    LongTermStrategyEngine,
    LongTermStrategyPolicy,
    calculate_trailing_turnover,
)


def allocation(profile_confirmed=True):
    blockers = [] if profile_confirmed else ["INVESTOR_PROFILE_UNCONFIRMED"]
    return {
        "profile_confirmed": profile_confirmed,
        "blockers": blockers,
        "known_total_value": 1000,
        "liquidity_shortfall": 50,
        "economic_allocation": [
            {
                "asset_class": "LIQUIDITY",
                "status": "UNDERWEIGHT",
                "amount_to_target": 100,
            },
            {
                "asset_class": "FIXED_INCOME",
                "status": "UNDERWEIGHT",
                "amount_to_target": 300,
            },
            {
                "asset_class": "GOLD",
                "status": "UNDERWEIGHT",
                "amount_to_target": 100,
            },
            {
                "asset_class": "EQUITY",
                "status": "OVERWEIGHT",
                "amount_to_target": -500,
            },
        ],
    }


def concentration(breached=False):
    return {
        "hard_limit_breached": breached,
        "sectors": [
            {
                "sector": "TECHNOLOGY",
                "status": "BREACH" if breached else "OK",
            }
        ],
    }


def test_turnover_uses_half_gross_notional(tmp_path):
    path = tmp_path / "events.csv"
    path.write_text(
        "event_type,date,total_amount\n"
        "BUY,20260701,600\n"
        "SELL,20260702,400\n"
        "CASH_TRANSFER_IN,20260703,1000\n",
        encoding="utf-8",
    )
    result = calculate_trailing_turnover(path, 1000, "2026-07-20")
    assert result["available"] is True
    assert result["trade_count"] == 2
    assert result["one_way_notional"] == 500
    assert result["turnover"] == 0.5


def test_profile_and_stale_market_block_execution():
    engine = LongTermStrategyEngine(LongTermStrategyPolicy())
    unreliable = allocation(profile_confirmed=False)
    unreliable["blockers"].append("VALUATION_COVERAGE_LOW")
    result = engine.evaluate(
        as_of="2026-07-23",
        market_data_date="2026-07-20",
        allocation=unreliable,
        concentration=concentration(breached=True),
        turnover={"available": True, "turnover": 0.5},
        drawdown={"observations": 1, "data_ready": False},
    )
    assert result["state"] == "DATA_REVIEW"
    assert result["execution_ready"] is False
    assert result["allow_new_risk"] is False
    assert "MARKET_DATA_STALE" in result["blockers"]
    assert "TECHNOLOGY" in result["blocked_sectors"]
    assert result["contribution_priority"] == []


def test_turnover_breach_forces_cooling_off():
    engine = LongTermStrategyEngine(LongTermStrategyPolicy())
    result = engine.evaluate(
        as_of="2026-07-23",
        market_data_date="2026-07-23",
        allocation=allocation(),
        concentration=concentration(),
        turnover={"available": True, "turnover": 1.5},
        drawdown={"observations": 30, "data_ready": True, "allow_new_risk": True},
    )
    assert result["state"] == "TURNOVER_COOLDOWN"
    assert result["execution_ready"] is True
    assert result["allow_new_risk"] is False
    assert result["trade_budget"] == 0


def test_ready_plan_prioritises_liquidity_and_respects_review_interval():
    policy = LongTermStrategyPolicy(min_trade_amount=10)
    engine = LongTermStrategyEngine(policy)
    result = engine.evaluate(
        as_of="2026-07-23",
        market_data_date="2026-07-23",
        allocation=allocation(),
        concentration=concentration(),
        turnover={"available": True, "turnover": 0.2},
        drawdown={"observations": 30, "data_ready": True, "allow_new_risk": True},
        last_review_date="2026-07-10",
    )
    assert result["state"] == "MONITOR"
    assert result["review_due"] is False
    assert result["trade_budget"] == 0
    assert result["contribution_priority"][0]["asset_class"] == "LIQUIDITY"


def test_policy_file_round_trip(tmp_path):
    path = tmp_path / "policy.json"
    path.write_text(
        json.dumps({"review_interval_days": 90, "max_rebalance_turnover": 0.03}),
        encoding="utf-8",
    )
    policy = LongTermStrategyPolicy.load(path)
    assert policy.review_interval_days == 90
    assert policy.max_rebalance_turnover == 0.03
