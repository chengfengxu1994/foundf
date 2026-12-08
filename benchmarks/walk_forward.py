"""Walk-forward execution and Qlib RollingGen protocol comparison."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd

from backtest_engine.v2 import (
    CostModel,
    PriceSeriesEvidence,
    TOTAL_RETURN_BASIS,
    UniverseMembership,
    WalkForwardEngine,
)
from backtest_engine.v2.runner import build_strategy
from foundf_db import Warehouse


def qlib_rolling_segments(
    start: str,
    end: str,
    *,
    step_days: int = 90,
    rtype: str = "expanding",
) -> list[dict[str, dict[str, list[str]]]]:
    import qlib
    from qlib.workflow.task.gen import RollingGen

    with tempfile.TemporaryDirectory() as directory:
        calendar = Path(directory) / "calendars"
        calendar.mkdir()
        calendar.joinpath("day.txt").write_text(
            "\n".join(pd.date_range(start, end).strftime("%Y-%m-%d")),
            encoding="utf-8",
        )
        qlib.init(provider_uri=directory)
        start_date = pd.Timestamp(start)
        first_train_end = start_date + pd.DateOffset(months=12) - pd.Timedelta(days=1)
        first_test_start = first_train_end + pd.Timedelta(days=1)
        task = {
            "dataset": {
                "kwargs": {
                    "segments": {
                        "train": (start, first_train_end.strftime("%Y-%m-%d")),
                        "test": (
                            first_test_start.strftime("%Y-%m-%d"),
                            end,
                        ),
                    }
                }
            }
        }
        output = RollingGen(step=step_days, rtype=rtype).generate(task)
    return output


def run_walk_forward(
    open_prices: pd.DataFrame,
    close_prices: pd.DataFrame,
) -> dict[str, Any]:
    open_prices = open_prices.copy()
    close_prices = close_prices.copy()
    open_prices["BENCHMARK"] = open_prices.mean(axis=1)
    close_prices["BENCHMARK"] = close_prices.mean(axis=1)
    start = close_prices.index[0].strftime("%Y-%m-%d")
    end = close_prices.index[-1].strftime("%Y-%m-%d")
    with tempfile.TemporaryDirectory() as directory:
        warehouse = Warehouse(Path(directory) / "walk_forward.duckdb")
        warehouse.init()
        rows = []
        for symbol in close_prices.columns:
            for day in close_prices.index:
                close = float(close_prices.loc[day, symbol])
                open_price = float(open_prices.loc[day, symbol])
                rows.append({
                    "date": day.strftime("%Y-%m-%d"),
                    "symbol": symbol,
                    "open": open_price,
                    "high": max(open_price, close),
                    "low": min(open_price, close),
                    "close": close,
                    "volume": 1_000_000.0,
                    "adj_factor": 1.0,
                    "source": "foundf-synthetic-benchmark-v1",
                })
        warehouse.insert("daily_price", rows)
        assets = [symbol for symbol in close_prices.columns if symbol != "BENCHMARK"]
        memberships = [
            UniverseMembership(symbol, start, None, "foundf-synthetic-membership-v1")
            for symbol in assets
        ]
        evidence = [
            PriceSeriesEvidence(
                symbol=symbol,
                basis=TOTAL_RETURN_BASIS,
                price_field="close",
                source_id="foundf-synthetic-benchmark-v1",
            )
            for symbol in close_prices.columns
        ]
        benchmark_closes = tuple(
            (day.strftime("%Y-%m-%d"), float(close_prices.loc[day, "BENCHMARK"]))
            for day in close_prices.index
        )
        engine = WalkForwardEngine(
            warehouse,
            train_months=12,
            test_months=3,
            step_months=3,
            minimum_universe_size=min(6, len(assets)),
            minimum_train_sessions=120,
            minimum_test_sessions=20,
        )
        evidence_result = engine.run(
            build_strategy({}, benchmark_closes),
            strategy_id="benchmark-multifactor",
            strategy_version="0.1.0",
            memberships=memberships,
            price_evidence=evidence,
            benchmark_symbol="BENCHMARK",
            benchmark_id="foundf-synthetic-benchmark-v1",
            cost_model=CostModel("benchmark-cost", 2.5, 15.0),
            start_date=start,
            end_date=end,
        )
        planned_windows = engine.build_windows(start, end)
        warehouse.close()
    qlib_windows = qlib_rolling_segments(start, end)
    return {
        "status": "OK",
        "assets": len(assets),
        "sessions": len(close_prices),
        "foundf_summary": evidence_result["summary"],
        "foundf_windows": len(evidence_result["windows"]),
        "foundf_window_protocol": [
            {key: value.isoformat() for key, value in window.items()}
            for window in planned_windows
        ],
        "qlib_rollinggen": {
            "status": "OK",
            "task_count": len(qlib_windows),
            "step_days": 90,
            "rtype": "expanding",
            "note": "Qlib RollingGen uses calendar-day steps; FoundF uses exact calendar months, so window counts are not expected to match.",
            "first_three_tasks": qlib_windows[:3],
        },
        "research_only": True,
        "automatic_trade_allowed": False,
    }
