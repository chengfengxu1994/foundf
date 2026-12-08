from datetime import date, timedelta

import numpy as np
import pytest

from backtest_engine.v2 import (
    CostModel,
    PriceSeriesEvidence,
    UniverseMembership,
    WalkForwardDataError,
    WalkForwardEngine,
)
from foundf_db import Warehouse


def sessions():
    current = date(2023, 1, 2)
    result = []
    while current <= date(2025, 3, 31):
        if current.weekday() < 5:
            result.append(current)
        current += timedelta(days=1)
    return result


@pytest.fixture()
def warehouse(tmp_path):
    value = Warehouse(tmp_path / "walk-forward.duckdb")
    value.init()
    days = sessions()
    rows = []
    for index, symbol in enumerate(("AAA", "BBB", "BENCHMARK")):
        returns = 0.0002 + index * 0.00005 + np.sin(np.arange(len(days)) / 13) * 0.002
        closes = (80 + index * 20) * np.cumprod(1 + returns)
        for day, close in zip(days, closes):
            rows.append({
                "date": day.isoformat(), "symbol": symbol,
                "open": float(close * 0.999), "high": float(close * 1.003),
                "low": float(close * 0.997), "close": float(close),
                "volume": 10000.0, "adj_factor": 1.0, "source": "synthetic-test-v1",
            })
    value.insert("daily_price", rows)
    yield value
    value.close()


def memberships():
    return [
        UniverseMembership(symbol, "2023-01-01", None, "synthetic-membership-v1")
        for symbol in ("AAA", "BBB")
    ]


def evidence():
    return [
        PriceSeriesEvidence(symbol, "TOTAL_RETURN_ADJUSTED", "close", "synthetic-prices-v1")
        for symbol in ("AAA", "BBB", "BENCHMARK")
    ]


def run(engine, strategy=None, memberships_override=None, evidence_override=None, cost=None):
    return engine.run(
        strategy or (lambda training, context: {"AAA": 0.6, "BBB": 0.3}),
        strategy_id="test-fixed-mix", strategy_version="1.0.0",
        memberships=memberships_override or memberships(),
        price_evidence=evidence_override or evidence(),
        benchmark_symbol="BENCHMARK", benchmark_id="synthetic-benchmark-v1",
        cost_model=cost or CostModel("test-cost", commission_bps=5, slippage_bps=10),
        start_date="2023-01-02", end_date="2025-03-31",
    )


def test_pit_windows_costs_benchmark_and_safety_contract(warehouse):
    engine = WalkForwardEngine(
        warehouse, train_months=12, test_months=3, step_months=3,
        minimum_universe_size=2, minimum_train_sessions=120, minimum_test_sessions=20,
    )
    calls = []

    def strategy(training, context):
        assert set(training) == {"AAA", "BBB"}
        assert all(rows and max(row["date"] for row in rows) <= context.train_end for rows in training.values())
        calls.append(context.train_end)
        return {"AAA": 0.6, "BBB": 0.3}

    result = run(engine, strategy=strategy)
    assert len(calls) == len(result["windows"]) == 4
    assert result["schema_version"] == "foundf.walk_forward_evidence.v1"
    assert result["oos_protocol"]["execution_lag_sessions"] == 1
    assert result["data_provenance"]["missing_prices_zero_filled"] is False
    assert result["research_only"] is True
    assert result["production_change_allowed"] is False
    assert result["automatic_trade_allowed"] is False
    for window in result["windows"]:
        assert window["train_end"] < window["test_start"]
        assert window["net_return"] == pytest.approx(window["gross_return"] - window["cost_return"])
        assert window["excess_return"] == pytest.approx(window["net_return"] - window["benchmark_return"])
        assert window["cost_return"] > 0
    assert result["windows"][0]["cost_return"] == pytest.approx(0.9 * 15 / 10000)


def test_symbol_outside_point_in_time_universe_is_rejected(warehouse):
    engine = WalkForwardEngine(
        warehouse, train_months=12, test_months=3, step_months=3,
        minimum_universe_size=2, minimum_train_sessions=120, minimum_test_sessions=20,
    )
    with pytest.raises(WalkForwardDataError) as caught:
        run(engine, strategy=lambda training, context: {"BENCHMARK": 1.0})
    assert caught.value.code == "STRATEGY_SYMBOL_OUTSIDE_UNIVERSE"


def test_missing_price_evidence_is_rejected(warehouse):
    engine = WalkForwardEngine(warehouse)
    with pytest.raises(WalkForwardDataError) as caught:
        run(engine, evidence_override=evidence()[:-1])
    assert caught.value.code == "PRICE_EVIDENCE_MISSING"


def test_zero_cost_and_unproven_adjustment_are_rejected(warehouse):
    engine = WalkForwardEngine(warehouse)
    with pytest.raises(WalkForwardDataError) as caught:
        run(engine, cost=CostModel("invalid", 0, 0))
    assert caught.value.code == "COST_MODEL_INVALID"
    invalid = evidence()
    invalid[0] = PriceSeriesEvidence("AAA", "RAW_UNADJUSTED", "close", "unverified")
    with pytest.raises(WalkForwardDataError) as caught:
        run(engine, evidence_override=invalid)
    assert caught.value.code == "TOTAL_RETURN_ADJUSTMENT_NOT_PROVEN"


def test_overlapping_membership_is_rejected(warehouse):
    engine = WalkForwardEngine(warehouse)
    overlap = memberships() + [UniverseMembership("AAA", "2024-01-01", None, "overlap")]
    with pytest.raises(WalkForwardDataError) as caught:
        run(engine, memberships_override=overlap)
    assert caught.value.code == "MEMBERSHIP_INTERVAL_OVERLAP"


def test_future_price_updates_do_not_change_training_snapshot(warehouse):
    engine = WalkForwardEngine(
        warehouse, train_months=12, test_months=3, step_months=3,
        minimum_universe_size=2, minimum_train_sessions=120, minimum_test_sessions=20,
    )
    observed = []

    def capture(training, context):
        if context.index == 0:
            observed.append(training)
        return {"AAA": 0.6, "BBB": 0.3}

    run(engine, strategy=capture)
    first_train_end = engine.build_windows("2023-01-02", "2025-03-31")[0]["train_end"]
    warehouse.query(
        "UPDATE daily_price SET close = close * 1000 WHERE date > CAST(? AS DATE)",
        [first_train_end.isoformat()],
    )
    run(engine, strategy=capture)
    assert observed[0] == observed[1]


def _pit_execution_plan(warehouse, statuses=None, delist=False, missing_benchmark=False):
    days = [date(2024, 1, 2) + timedelta(days=index) for index in range(4)]
    prices = {"AAA": {}, "BBB": {}, "BENCHMARK": {}}
    for index, day in enumerate(days):
        prices["BBB"][day] = {"open": 50.0, "close": 50.0 + index}
        prices["BENCHMARK"][day] = {"open": 200.0, "close": 200.0 + index}
        if index != 1:
            prices["AAA"][day] = {"open": 100.0, "close": 100.0 + index * 10}
    if missing_benchmark:
        del prices["BENCHMARK"][days[2]]

    class StatusView:
        def trade_status(self, symbol, day):
            return (statuses or {}).get((symbol, day))

    engine = WalkForwardEngine(
        warehouse, pit_v2_mode=True, minimum_test_sessions=4,
        pit_status_view=StatusView(),
    )
    return engine._pit_v2_exec_plan(
        window={"test_start": days[0], "test_end": days[-1]},
        index=0,
        selected=("AAA", "BBB"),
        benchmark_symbol="BENCHMARK",
        all_prices=prices,
        membership_end={"AAA": days[1] if delist else None, "BBB": None},
    ), days


def test_pit_execution_carries_only_explicit_suspension(warehouse):
    result, days = _pit_execution_plan(
        warehouse, statuses={("AAA", date(2024, 1, 3)): 0},
    )
    assert result["closes"]["AAA"][days[1]] == 100.0
    assert result["suspension_carry_days"] == 1
    assert result["delisting_exits"] == 0


def test_pit_execution_freezes_delisted_value_after_last_available_close(warehouse):
    result, days = _pit_execution_plan(warehouse, delist=True)
    assert result["closes"]["AAA"][days[1]] == 100.0
    assert result["closes"]["AAA"][days[-1]] == 100.0
    assert result["delisting_exits"] == 1


def test_pit_execution_rejects_unexplained_price_and_benchmark_gaps(warehouse):
    with pytest.raises(WalkForwardDataError) as caught:
        _pit_execution_plan(warehouse)
    assert caught.value.code == "PRICE_DATA_GAP"
    with pytest.raises(WalkForwardDataError) as caught:
        _pit_execution_plan(
            warehouse,
            statuses={("AAA", date(2024, 1, 3)): 0},
            missing_benchmark=True,
        )
    assert caught.value.code == "BENCHMARK_SESSION_MISSING"
