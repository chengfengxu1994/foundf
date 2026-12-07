from __future__ import annotations

from copy import deepcopy
from datetime import date
import json
import math
import statistics

import pytest

from strategy_manager.evidence_adapter import (
    EvidenceContractError,
    adapt_walk_forward_evidence,
)
from strategy_manager.evolution import (
    EvolutionPolicy,
    StrategyEvolutionGovernor,
    _load_latest_walk_forward,
)


def qualified_evidence() -> dict:
    windows = []
    for year in range(2020, 2027):
        gross = 0.04
        turnover = 0.30
        cost = turnover * 30 / 10_000
        benchmark = 0.015
        net = gross - cost
        daily_returns = [
            0.02,
            -0.005,
            (1 + net) / (1.02 * 0.995) - 1,
        ]
        sharpe = (
            statistics.mean(daily_returns)
            / statistics.stdev(daily_returns)
            * math.sqrt(252)
        )
        nav = peak = 1.0
        max_drawdown = 0.0
        for value in daily_returns:
            nav *= 1 + value
            peak = max(peak, nav)
            max_drawdown = min(max_drawdown, nav / peak - 1)
        windows.append(
            {
                "train_start": f"{year - 3}-01-01",
                "train_end": f"{year - 1}-12-31",
                "test_start": f"{year}-01-01",
                "test_end": f"{year}-06-30",
                "gross_return": gross,
                "cost_return": cost,
                "net_return": net,
                "benchmark_return": benchmark,
                "excess_return": net - benchmark,
                "turnover": turnover,
                "sharpe": sharpe,
                "max_drawdown": max_drawdown,
                "sessions": len(daily_returns),
                "daily_net_returns": daily_returns,
            }
        )
    oos_days = sum(
        (
            date.fromisoformat(window["test_end"])
            - date.fromisoformat(window["test_start"])
        ).days
        + 1
        for window in windows
    )
    oos_years = oos_days / 365.25
    compounded = math.prod(1 + window["net_return"] for window in windows) - 1
    all_daily = [
        value
        for window in windows
        for value in window["daily_net_returns"]
    ]
    nav = peak = 1.0
    aggregate_drawdown = 0.0
    for value in all_daily:
        nav *= 1 + value
        peak = max(peak, nav)
        aggregate_drawdown = min(aggregate_drawdown, nav / peak - 1)
    return {
        "schema_version": "foundf.walk_forward_evidence.v1",
        "generated_at": "2026-07-30T00:00:00+00:00",
        "strategy_id": "mature_multifactor",
        "strategy_version": "research-1",
        "cost_model": {
            "included": True,
            "id": "cost-policy-1",
            "commission_bps": 10,
            "slippage_bps": 20,
        },
        "benchmark": {"id": "market-policy-1"},
        "oos_protocol": {
            "point_in_time": True,
            "execution_lag_sessions": 1,
        },
        "windows": windows,
        "summary": {
            "avg_annual_return": (
                (1 + compounded) ** (1 / oos_years) - 1
            ),
            "positive_window_ratio": 1.0,
            "positive_window_definition": "excess_return_after_cost",
            "avg_sharpe": sum(
                window["sharpe"] for window in windows
            ) / len(windows),
            "max_drawdown": aggregate_drawdown,
            "turnover": sum(
                window["turnover"] for window in windows
            ) / oos_years,
            "avg_excess_return": sum(
                window["excess_return"] for window in windows
            ) / len(windows),
        },
    }


def assert_rejected(evidence: dict, code: str) -> None:
    with pytest.raises(EvidenceContractError) as caught:
        adapt_walk_forward_evidence(evidence)
    assert caught.value.code == code


def test_adapts_explicit_qualified_evidence_without_mutating_input():
    evidence = qualified_evidence()
    original = deepcopy(evidence)

    adapted = adapt_walk_forward_evidence(evidence)

    assert evidence == original
    assert adapted["schema_version"] == (
        "foundf.strategy_evolution_walk_forward.v1"
    )
    assert isinstance(adapted["windows"], list)
    assert adapted["windows"][0]["test"] == "2020-01-01~2020-06-30"
    assert adapted["summary"]["turnover"] == pytest.approx(
        evidence["summary"]["turnover"]
    )
    assert adapted["evidence_metadata"]["automatic_weight_change"] is False
    gate = StrategyEvolutionGovernor(EvolutionPolicy()).backtest_gate(adapted)
    assert gate["passed"] is True


def test_rejects_unknown_schema():
    evidence = qualified_evidence()
    evidence["schema_version"] = "finance-intel.walk-forward.unversioned"
    assert_rejected(evidence, "UNKNOWN_EVIDENCE_SCHEMA")


def test_rejects_integer_windows():
    evidence = qualified_evidence()
    evidence["windows"] = 52
    assert_rejected(evidence, "WINDOWS_MUST_BE_LIST")


@pytest.mark.parametrize(
    ("field", "code"),
    [
        ("cost_model", "COST_MODEL_MISSING"),
        ("benchmark", "BENCHMARK_MISSING"),
        ("oos_protocol", "OOS_PROTOCOL_MISSING"),
    ],
)
def test_rejects_missing_cost_benchmark_or_oos(field: str, code: str):
    evidence = qualified_evidence()
    del evidence[field]
    assert_rejected(evidence, code)


def test_rejects_missing_window_cost():
    evidence = qualified_evidence()
    del evidence["windows"][0]["cost_return"]
    assert_rejected(evidence, "WINDOW_0_COST_RETURN_MISSING")


def test_rejects_missing_window_benchmark():
    evidence = qualified_evidence()
    del evidence["windows"][0]["benchmark_return"]
    assert_rejected(evidence, "WINDOW_0_BENCHMARK_RETURN_MISSING")


def test_rejects_invalid_out_of_sample_dates():
    evidence = qualified_evidence()
    evidence["windows"][0]["test_start"] = "2019-12-31"
    assert_rejected(evidence, "WINDOW_0_OOS_DATES_INVALID")


def test_rejects_missing_governance_metric():
    evidence = qualified_evidence()
    del evidence["summary"]["turnover"]
    assert_rejected(evidence, "SUMMARY_TURNOVER_MISSING")


def test_rejects_all_zero_placeholder_evidence():
    evidence = qualified_evidence()
    for window in evidence["windows"]:
        for name in (
            "gross_return",
            "cost_return",
            "net_return",
            "benchmark_return",
            "excess_return",
            "turnover",
            "sharpe",
            "max_drawdown",
        ):
            window[name] = 0.0
        window["daily_net_returns"] = [0.0, 0.0]
        window["sessions"] = 2
    evidence["summary"].update(
        {
            "avg_annual_return": 0.0,
            "positive_window_ratio": 0.0,
            "avg_sharpe": 0.0,
            "max_drawdown": 0.0,
            "turnover": 0.0,
            "avg_excess_return": 0.0,
        }
    )
    assert_rejected(evidence, "PLACEHOLDER_ALL_ZERO_EVIDENCE")


def test_rejects_silent_cost_or_benchmark_inconsistency():
    cost_evidence = qualified_evidence()
    cost_evidence["windows"][0]["net_return"] = 0.04
    assert_rejected(cost_evidence, "WINDOW_0_NET_COST_INCONSISTENT")

    benchmark_evidence = qualified_evidence()
    benchmark_evidence["windows"][0]["excess_return"] = 0.03
    assert_rejected(benchmark_evidence, "WINDOW_0_BENCHMARK_INCONSISTENT")


@pytest.mark.parametrize(
    ("field", "code"),
    [
        ("avg_annual_return", "AVG_ANNUAL_RETURN_INCONSISTENT"),
        ("avg_sharpe", "AVG_SHARPE_INCONSISTENT"),
        ("max_drawdown", "MAX_DRAWDOWN_INCONSISTENT"),
        ("turnover", "SUMMARY_TURNOVER_INCONSISTENT"),
    ],
)
def test_rejects_inflated_or_suppressed_summary_metrics(field: str, code: str):
    evidence = qualified_evidence()
    evidence["summary"][field] += 0.1
    assert_rejected(evidence, code)


def test_governance_loader_adapts_only_the_latest_strict_evidence(tmp_path):
    path = tmp_path / "walk_forward_20260730.json"
    path.write_text(
        json.dumps(qualified_evidence()),
        encoding="utf-8",
    )

    evidence, status = _load_latest_walk_forward(tmp_path)

    assert evidence is not None
    assert evidence["schema_version"] == (
        "foundf.strategy_evolution_walk_forward.v1"
    )
    assert status["status"] == "ACCEPTED"
    assert status["source_schema_version"] == (
        "foundf.walk_forward_evidence.v1"
    )


def test_latest_invalid_evidence_blocks_instead_of_falling_back(tmp_path):
    (tmp_path / "walk_forward_20260729.json").write_text(
        json.dumps(qualified_evidence()),
        encoding="utf-8",
    )
    invalid = qualified_evidence()
    invalid["schema_version"] = "unversioned"
    (tmp_path / "walk_forward_20260730.json").write_text(
        json.dumps(invalid),
        encoding="utf-8",
    )

    evidence, status = _load_latest_walk_forward(tmp_path)

    assert evidence is None
    assert status["status"] == "REJECTED"
    assert status["rejection_code"] == "UNKNOWN_EVIDENCE_SCHEMA"
