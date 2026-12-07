from portfolio_manager.rebalancing import (
    RebalancingEngine,
    staged_reduction_plan,
)


TARGETS = {
    "LIQUIDITY": 0.20,
    "FIXED_INCOME": 0.30,
    "GOLD": 0.10,
    "EQUITY": 0.40,
}


def holdings():
    return [
        {
            "symbol": "STOCK",
            "name": "权益",
            "asset_class": "EQUITY",
            "market_value": 700,
        },
        {
            "symbol": "BOND",
            "name": "债券",
            "asset_class": "FIXED_INCOME",
            "market_value": 100,
        },
    ]


def test_unconfirmed_ips_never_emits_trade():
    result = RebalancingEngine(TARGETS).plan(
        holdings(), 200, new_cash=100, data_ready=True, ips_confirmed=False
    )
    assert result["status"] == "DATA_REVIEW"
    assert result["trades"] == []


def test_new_cash_is_used_before_any_sell():
    result = RebalancingEngine(TARGETS).plan(
        holdings(),
        200,
        new_cash=100,
        buy_candidates={
            "FIXED_INCOME": [
                {"symbol": "BOND_NEW", "name": "固收", "estimated_cost_rate": 0.001}
            ],
            "GOLD": [
                {"symbol": "GOLD", "name": "黄金", "estimated_cost_rate": 0.001}
            ],
        },
        data_ready=True,
        ips_confirmed=True,
        allow_sell_simulation=False,
    )
    assert result["status"] == "SIMULATION_READY"
    assert result["trades"]
    assert all(item["action"] == "BUY" for item in result["trades"])
    assert all(item["amount_range"] for item in result["trades"])
    assert result["requires_user_confirmation"] is True


def test_sell_simulation_has_cost_and_before_after_comparison():
    result = RebalancingEngine(TARGETS).plan(
        holdings(),
        200,
        data_ready=True,
        ips_confirmed=True,
        allow_sell_simulation=True,
    )
    sell = next(item for item in result["trades"] if item["action"] == "SELL")
    assert sell["symbol"] == "STOCK"
    assert sell["expected_cost"]["total"] > 0
    assert result["violations_before"]
    assert result["after"]
    assert result["simulation_only"] is True


def test_staged_reduction_supports_custom_batch_and_cadence():
    result = staged_reduction_plan(
        symbol="02382",
        current_value=108000,
        portfolio_total=1000000,
        limit_weight=0.10,
        batches=4,
        cadence_days=7,
    )
    assert result["total_reduction"] == 8000
    assert len(result["batches"]) == 4
    assert result["batches"][-1]["earliest_day_offset"] == 21
