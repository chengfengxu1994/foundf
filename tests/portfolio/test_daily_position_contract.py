from __future__ import annotations

from datetime import date, datetime, timezone

from portfolio_manager.daily_position_contract import (
    COMPLETE_ACCOUNT_SCOPE,
    evaluate_live_position_snapshot,
    validate_daily_position_update,
)


def valid_payload():
    return {
        "schema_version": "foundf.daily_position.v1",
        "status": "READY",
        "as_of": "2026-07-23",
        "base_currency": "CNY",
        "positions": [
            {
                "symbol": "00700",
                "currency": "HKD",
                "shares": 100,
                "close_price_native": 460,
                "price_date": "2026-07-23",
                "price_source": "broker",
                "fx_to_cny": 0.9,
                "fx_source": "broker",
                "fx_timestamp": "2026-07-23T15:00:00+08:00",
                "market_value_native": 46000,
                "market_value_cny": 41400,
            }
        ],
        "cash_balances": [
            {
                "currency": "CNY",
                "balance_native": 8600,
                "fx_to_cny": 1,
                "fx_source": "broker",
                "fx_timestamp": "2026-07-23T15:00:00+08:00",
                "balance_cny": 8600,
            }
        ],
        "totals": {
            "positions_market_value_cny": 41400,
            "cash_cny": 8600,
            "total_asset_cny": 50000,
            "broker_total_asset_cny": 50000,
            "reconciliation_difference_cny": 0,
        },
    }


def test_valid_multicurrency_snapshot_passes():
    result = validate_daily_position_update(valid_payload())
    assert result["valid"] is True
    assert result["calculated_total_asset_cny"] == 50000


def test_missing_fx_and_fake_zero_are_rejected():
    payload = valid_payload()
    payload["positions"][0]["fx_to_cny"] = None
    payload["positions"][0]["market_value_cny"] = 0
    result = validate_daily_position_update(payload)
    assert result["valid"] is False
    assert "POSITION_0_VALUATION_MISSING" in result["errors"]
    assert "READY_STATUS_CONTRADICTS_VALIDATION" in result["errors"]


def test_broker_reconciliation_difference_blocks_ready_snapshot():
    payload = valid_payload()
    payload["totals"]["broker_total_asset_cny"] = 49000
    payload["totals"]["reconciliation_difference_cny"] = 1000
    result = validate_daily_position_update(payload)
    assert result["valid"] is False
    assert "BROKER_RECONCILIATION_FAILED" in result["errors"]


def test_future_price_date_is_rejected():
    payload = valid_payload()
    payload["positions"][0]["price_date"] = "2026-07-24"
    result = validate_daily_position_update(payload)
    assert "POSITION_0_PRICE_DATE_AFTER_AS_OF" in result["errors"]


def test_nan_and_infinity_are_missing_not_serialized_as_numbers():
    payload = valid_payload()
    payload["positions"][0]["close_price_native"] = float("nan")
    payload["positions"][0]["market_value_native"] = float("inf")
    result = validate_daily_position_update(payload)
    assert result["valid"] is False
    assert "POSITION_0_VALUATION_MISSING" in result["errors"]


def test_fx_source_and_timestamp_are_required():
    payload = valid_payload()
    payload["positions"][0].pop("fx_source")
    payload["cash_balances"][0]["fx_timestamp"] = ""
    result = validate_daily_position_update(payload)
    assert "POSITION_0_FX_SOURCE_MISSING" in result["errors"]
    assert "CASH_0_FX_TIMESTAMP_INVALID" in result["errors"]


def test_stale_snapshot_is_flagged_without_breaking_structural_contract():
    result = validate_daily_position_update(
        valid_payload(),
        today=date(2026, 10, 20),
        max_age_days=3,
    )

    assert result["valid"] is True
    assert result["as_of_age_days"] == 89
    assert result["stale"] is True
    assert any(
        warning.startswith("STALE_SNAPSHOT")
        for warning in result["warnings"]
    )


# ── 实时闸门：结构合法 ≠ 可用于今日估值 ──────────────────────────

def test_live_gate_rejects_stale_payload_that_structurally_validates():
    # 复现评审探针：valid=True + stale=True 的旧快照曾被当成“已校验”。
    structural = validate_daily_position_update(
        valid_payload(), today=date(2026, 10, 20), max_age_days=3
    )
    assert structural["valid"] is True
    assert structural["stale"] is True

    live = evaluate_live_position_snapshot(
        valid_payload(),
        now=datetime(2026, 10, 20, 9, 0, tzinfo=timezone.utc),
        require_complete_account_scope=False,
    )

    assert live["valid"] is False
    assert "SNAPSHOT_STALE" in live["errors"]


def test_live_gate_rejects_future_as_of_and_future_capture_time():
    payload = valid_payload()
    payload["as_of"] = "2026-10-30"
    live = evaluate_live_position_snapshot(
        payload,
        now=datetime(2026, 10, 20, 9, 0, tzinfo=timezone.utc),
        require_complete_account_scope=False,
    )
    assert live["valid"] is False
    assert "SNAPSHOT_AS_OF_IN_FUTURE" in live["errors"]

    payload = valid_payload()
    payload["generated_at"] = "2026-10-20T12:00:00+00:00"
    live = evaluate_live_position_snapshot(
        payload,
        now=datetime(2026, 10, 20, 9, 0, tzinfo=timezone.utc),
        require_complete_account_scope=False,
    )
    assert "SNAPSHOT_CAPTURE_TIME_IN_FUTURE" in live["errors"]


def test_live_gate_requires_declared_complete_account_scope():
    payload = valid_payload()
    payload["as_of"] = "2026-10-20"
    payload["generated_at"] = "2026-10-20T01:00:00+00:00"
    live = evaluate_live_position_snapshot(
        payload,
        now=datetime(2026, 10, 20, 9, 0, tzinfo=timezone.utc),
        require_complete_account_scope=True,
    )
    assert live["valid"] is False
    assert "ACCOUNT_SCOPE_UNVERIFIED" in live["errors"]

    payload["account_scope"] = COMPLETE_ACCOUNT_SCOPE
    payload["complete_account_coverage"] = True
    live = evaluate_live_position_snapshot(
        payload,
        now=datetime(2026, 10, 20, 9, 0, tzinfo=timezone.utc),
        require_complete_account_scope=True,
    )
    assert live["valid"] is True, live["errors"]


def test_live_gate_allows_declared_partial_scope_only_for_observation():
    payload = valid_payload()
    payload["as_of"] = "2026-10-20"
    payload["generated_at"] = "2026-10-20T01:00:00+00:00"
    payload["account_scope"] = "EASTMONEY_ONLY"
    payload["complete_account_coverage"] = False

    observation = evaluate_live_position_snapshot(
        payload,
        now=datetime(2026, 10, 20, 9, 0, tzinfo=timezone.utc),
        require_complete_account_scope=False,
    )
    complete = evaluate_live_position_snapshot(
        payload,
        now=datetime(2026, 10, 20, 9, 0, tzinfo=timezone.utc),
        require_complete_account_scope=True,
    )

    assert observation["valid"] is True, observation["errors"]
    assert complete["valid"] is False
    assert "ACCOUNT_SCOPE_INCOMPLETE" in complete["errors"]


# ── 在途资金（逆回购质押本金 / 当日买入待交收）────────────────────────────
#
# 合成在途资金示例：券商自报总资产含质押本金，而「持仓市值 + 可用现金」不含。
# 这里锁定新口径：
# total == 持仓 + 现金 + in_flight，且 in_flight 必须显式为非负数。


def test_in_flight_makes_repo_collateral_reconcile():
    payload = valid_payload()
    payload["totals"]["positions_market_value_cny"] = 54990.0
    payload["totals"]["cash_cny"] = 2880.55
    payload["totals"]["in_flight_cny"] = 60000.0
    payload["totals"]["total_asset_cny"] = 117870.55
    payload["totals"]["broker_total_asset_cny"] = 117870.55
    payload["totals"]["reconciliation_difference_cny"] = 0.0
    payload["positions"] = [
        {
            "symbol": "600036",
            "currency": "CNY",
            "shares": 200,
            "close_price_native": 274.95,
            "price_date": "2026-07-23",
            "price_source": "PHONEBROKER_CMS_APPROVED",
            "fx_to_cny": 1.0,
            "fx_source": "IDENTITY_CNY",
            "fx_timestamp": "2026-07-23T15:00:00+08:00",
            "market_value_native": 54990.0,
            "market_value_cny": 54990.0,
        }
    ]
    payload["cash_balances"][0]["balance_cny"] = 2880.55
    payload["cash_balances"][0]["balance_native"] = 2880.55
    # 持仓市值 54,990 + 可用现金 2,880.55 = 57,870.55，距离券商自报的
    # 117,870.55 正好差 60,000（逆回购在途），由 in_flight 一项解释。
    result = validate_daily_position_update(payload)
    assert result["calculated_in_flight_cny"] == 60000.0
    assert result["calculated_total_asset_cny"] == 117870.55
    assert "TOTAL_ASSET_MISMATCH" not in result["errors"]
    assert "POSITIONS_TOTAL_MISMATCH" not in result["errors"]


def test_absent_in_flight_defaults_to_zero_and_preserves_legacy_totals():
    """不给 in_flight 时行为与历史合同完全一致（缺省 0）。"""

    result = validate_daily_position_update(valid_payload())
    assert result["calculated_in_flight_cny"] == 0.0
    assert result["calculated_total_asset_cny"] == 50000


def test_negative_in_flight_is_rejected():
    payload = valid_payload()
    payload["totals"]["in_flight_cny"] = -1.0
    result = validate_daily_position_update(payload)
    assert result["valid"] is False
    assert "IN_FLIGHT_NEGATIVE" in result["errors"]


def test_in_flight_changes_total_mismatch_verdict():
    """把 in_flight 填错会让总额勾不上，说明它真在参与计算而非摆设。"""

    payload = valid_payload()
    payload["totals"]["total_asset_cny"] = 70000
    payload["totals"]["broker_total_asset_cny"] = 70000
    payload["totals"]["reconciliation_difference_cny"] = -20000
    payload["totals"]["in_flight_cny"] = 0
    result = validate_daily_position_update(payload)
    assert "TOTAL_ASSET_MISMATCH" in result["errors"]

    payload["totals"]["in_flight_cny"] = 20000
    result = validate_daily_position_update(payload)
    assert "TOTAL_ASSET_MISMATCH" not in result["errors"]
