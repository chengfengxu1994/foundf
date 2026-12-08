from __future__ import annotations

import json

import pytest

from portfolio_manager.asset_allocation import (
    AllocationPolicy,
    AssetAllocationEngine,
    classify_holding,
)
from portfolio_manager import daily_run


def policy(**updates):
    raw = {
        "policy_id": "test",
        "policy_version": "1",
        "profile_confirmed": True,
        "targets": {
            "LIQUIDITY": 0.20,
            "FIXED_INCOME": 0.30,
            "GOLD": 0.10,
            "EQUITY": 0.40,
        },
        "bands": {
            "LIQUIDITY": [0.15, 0.25],
            "FIXED_INCOME": [0.25, 0.35],
            "GOLD": [0.05, 0.15],
            "EQUITY": [0.35, 0.45],
        },
        "min_valuation_coverage": 0.95,
        "max_unknown_weight": 0.05,
        "min_liquidity_pct": 0.15,
    }
    raw.update(updates)
    return AllocationPolicy.from_mapping(raw)


def test_policy_rejects_targets_that_do_not_sum_to_one():
    with pytest.raises(ValueError, match="sum"):
        policy(
            targets={
                "LIQUIDITY": 0.20,
                "FIXED_INCOME": 0.20,
                "GOLD": 0.10,
                "EQUITY": 0.40,
            }
        )


def test_etf_wrapper_is_classified_by_underlying_exposure():
    p = policy()
    result = classify_holding(
        {"symbol": "518880", "name": "黄金ETF"},
        p,
    )
    assert result == {
        "instrument_type": "ETF",
        "economic_asset_class": "GOLD",
    }


def test_generic_etf_remains_unknown_without_lookthrough_data():
    result = classify_holding(
        {"symbol": "999999", "name": "全球配置ETF"},
        policy(),
    )
    assert result["instrument_type"] == "ETF"
    assert result["economic_asset_class"] == "UNKNOWN"


def test_low_price_coverage_blocks_rebalancing_advice():
    result = AssetAllocationEngine(policy()).assess(
        [
            {"symbol": "AAA", "name": "股票A", "market_value": 400, "cost": 400},
            {"symbol": "BBB", "name": "股票B", "market_value": 0, "cost": 500},
        ],
        cash=100,
    )
    assert result["valuation_coverage"] == 0.5
    assert result["actionable"] is False
    assert "VALUATION_COVERAGE_LOW" in result["blockers"]
    assert {row["action"] for row in result["economic_allocation"]} == {"DATA_REVIEW"}


def test_unconfirmed_profile_blocks_even_with_complete_prices():
    p = policy(profile_confirmed=False)
    result = AssetAllocationEngine(p).assess(
        [{"symbol": "AAA", "name": "股票A", "market_value": 800, "cost": 700}],
        cash=200,
    )
    assert result["actionable"] is False
    assert "INVESTOR_PROFILE_UNCONFIRMED" in result["blockers"]


def test_complete_portfolio_reports_drift_and_cashflow_first_action():
    p = policy(
        symbol_overrides={
            "BOND1": {
                "instrument_type": "BOND",
                "economic_asset_class": "FIXED_INCOME",
            }
        }
    )
    result = AssetAllocationEngine(p).assess(
        [
            {"symbol": "BOND1", "name": "固收产品", "market_value": 200},
            {"symbol": "518880", "name": "黄金ETF", "market_value": 100},
            {"symbol": "AAA", "name": "股票A", "market_value": 600},
        ],
        cash=100,
    )
    rows = {row["asset_class"]: row for row in result["economic_allocation"]}
    assert result["actionable"] is True
    assert rows["EQUITY"]["status"] == "OVERWEIGHT"
    assert rows["EQUITY"]["action"] == "REDUCE"
    assert rows["FIXED_INCOME"]["status"] == "UNDERWEIGHT"
    assert rows["FIXED_INCOME"]["action"] == "ADD_WITH_NEW_CASH"
    assert result["liquidity_shortfall"] == 50


def test_daily_report_exposes_allocation_blockers_and_unpriced_assets(
    tmp_path, monkeypatch
):
    p = policy(profile_confirmed=False)
    holdings = [
        {
            "symbol": "AAA",
            "name": "股票A",
            "price": 10,
            "market_value": 800,
            "cost": 700,
            "pnl_rate": 14.29,
        },
        {
            "symbol": "BBB",
            "name": "未估值基金",
            "price": 0,
            "market_value": 0,
            "cost": 200,
            "pnl_rate": None,
        },
    ]
    allocation = AssetAllocationEngine(p).assess(holdings, cash=200)
    portfolio = {
        "total_asset_market": 1000,
        "total_asset_book": 1200,
        "cash": 200,
        "unrealized_pnl": 100,
        "holdings_count": 2,
        "unpriced_holdings_count": 1,
        "unpriced_cost_reference": 200,
        "valuation_coverage_pct": allocation["valuation_coverage"] * 100,
        "returns": {"xirr": "N/A", "simple": "N/A"},
        "holdings": holdings,
    }
    risk = {
        "top3_concentration_pct": 80,
        "cash_pct": 20,
        "cn_exposure_pct": 100,
        "hk_exposure_pct": 0,
        "winners": 1,
        "losers": 0,
        "top3_holdings": [],
    }
    monkeypatch.setattr(daily_run, "REPORTS", tmp_path)

    report = daily_run.step_report(portfolio, risk, {}, allocation)

    assert "Strategic Asset Allocation" in report
    assert "INVESTOR_PROFILE_UNCONFIRMED" in report
    assert "1 holdings are unpriced" in report
    assert "| BBB | 未估值基金 | 0.00 | - | N/A |" in report


def test_daily_allocation_step_appends_auditable_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(daily_run, "DATA", tmp_path)
    monkeypatch.setattr(
        AllocationPolicy,
        "load",
        classmethod(lambda cls, *args, **kwargs: policy(profile_confirmed=False)),
    )
    portfolio = {
        "date": "2026-07-23",
        "cash": 200,
        "holdings": [
            {
                "symbol": "AAA",
                "name": "股票A",
                "market_value": 800,
                "cost": 700,
            }
        ],
    }

    result = daily_run.step_allocation(portfolio)

    rows = [
        json.loads(line)
        for line in (tmp_path / "asset_allocation_history.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert result["actionable"] is False
    assert rows[0]["as_of"] == "2026-07-23"
    assert rows[0]["policy_version"] == result["policy_version"]
    assert rows[0]["blockers"] == result["blockers"]
