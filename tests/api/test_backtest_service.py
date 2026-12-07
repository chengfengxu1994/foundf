from __future__ import annotations

import json
from pathlib import Path

import pytest

from api.backtest_service import MISSING, build_backtest_compare


def _make_bundle(root: Path) -> Path:
    bundle = root / "adhoc_backtest" / "repro_bundle"
    bundle.mkdir(parents=True)
    (bundle / "manifest.json").write_text(json.dumps({
        "schema": "foundf.repro_bundle.v1",
        "generated_at": "2026-08-13T13:07:02+00:00",
        "git_commit": "2724886",
        "strategy_spec_id": "adhoc_year_compare.v1",
        "universe_size": 95,
        "rebalance_periods": 47,
        "trade_records": 2,
        "config": {"top_n": 6, "cost_bps_per_side": 17.5},
        "data_snapshot_hash": {"prices_hash": "ab" * 32},
        "code_hash": "cd" * 32,
        "results": {"strategy": {"2024": {"return": 0.4822}}},
    }), encoding="utf-8")
    (bundle / "trades.jsonl").write_text(
        '{"exec_date": "2021-02-01", "symbol": "601288", "side": "BUY", '
        '"shares": 0.0733, "price": 2.2675, "notional": 0.166375, '
        '"fee": 0.00029, "price_source": "open"}\n'
        '{"exec_date": "2021-03-01", "symbol": "601288", "side": "SELL", '
        '"shares": 0.0733, "price": 3.1, "notional": 0.227, '
        '"fee": 0.0004, "price_source": "open"}\n',
        encoding="utf-8",
    )
    (bundle / "nav_daily.csv").write_text(
        "date,nav\n2021-01-04,1.0\n2021-01-05,1.01\n", encoding="utf-8")
    (bundle / "factor_panels.jsonl").write_text(
        json.dumps({"date": "2021-01-29", "records": [{
            "date": "2021-01-29", "symbol": "601288",
            "composite": 0.83, "value_score": 0.71,
            "mom_rank": 0.62, "risk_score": 0.44,
        }], "selected": ["601288"]}) + "\n",
        encoding="utf-8",
    )
    (root / "adhoc_backtest" / "year_compare_2022_2024.json").write_text(
        json.dumps({"schema": "foundf.adhoc_year_compare.v1",
                    "disclaimer": "一次性对照", "universe_size": 95,
                    "strategy": {"2024": {"return": 0.4822}},
                    "csi300": {"2024": {"return": 0.1}},
                    "sp500": {"2024": {"return": 0.2}},
                    "nav_end": {}}),
        encoding="utf-8",
    )
    return bundle


def test_build_backtest_compare_full(tmp_path):
    _make_bundle(tmp_path)
    data = build_backtest_compare(tmp_path)
    assert data["status"] == "OK"
    assert data["decision_ready"] is True
    assert data["manifest"]["universe_size"] == 95
    assert data["manifest"]["prices_hash_short"] == "ab" * 6
    trades = data["trades"]
    assert trades["count"] == 2
    assert trades["records"][0]["side"] == "BUY"
    assert trades["records"][1]["side"] == "SELL"
    # 无 DB 时名称为 None；原因来自 factor_panels（BUY=因子分，SELL=调出）
    assert trades["records"][0]["display_name"] is None
    assert "综合 0.83" in trades["records"][0]["reason"]
    assert "调出" in trades["records"][1]["reason"]
    assert "归一" in trades["caliber"]
    assert data["nav_daily"]["count"] == 2
    assert data["nav_daily"]["series"][1] == {"date": "2021-01-05", "nav": 1.01}
    assert data["nav_daily"]["benchmark"]["status"] == MISSING
    assert data["year_compare"]["strategy"]["2024"]["return"] == 0.4822
    assert data["nav_compare"]["status"] == MISSING


def test_build_backtest_compare_missing_everything(tmp_path):
    data = build_backtest_compare(tmp_path)
    assert data["status"] == MISSING
    assert data["decision_ready"] is False
    assert data["manifest"]["status"] == MISSING
    assert data["trades"] == {"status": MISSING, "records": []}
    assert data["nav_daily"]["status"] == MISSING
    assert data["nav_daily"]["series"] == []
    assert data["year_compare"]["status"] == MISSING
    assert data["risk_free_current"]["status"] == MISSING


def test_current_risk_free_curve_is_loaded_from_database(tmp_path):
    import duckdb

    _make_bundle(tmp_path)
    db = tmp_path / "finance.duckdb"
    connection = duckdb.connect(str(db))
    connection.execute(
        "CREATE TABLE risk_free_curve_daily ("
        "date DATE, currency VARCHAR, tenor VARCHAR, yield_pct DOUBLE, "
        "source VARCHAR, fetched_at TIMESTAMP)"
    )
    connection.executemany(
        "INSERT INTO risk_free_curve_daily VALUES (?, 'CNY', ?, ?, ?, ?)",
        [
            ("2026-09-01", "3M", 1.2353, "chinabond_official", None),
            ("2026-09-01", "10Y", 1.6834, "chinabond_official", None),
        ],
    )
    connection.close()

    current = build_backtest_compare(tmp_path, db)["risk_free_current"]
    assert current["status"] == "OK"
    assert current["points"]["3M"]["yield_pct"] == 1.2353
    assert current["points"]["10Y"]["date"] == "2026-09-01"


def test_build_backtest_compare_corrupt_files_fail_closed(tmp_path):
    bundle = _make_bundle(tmp_path)
    (bundle / "manifest.json").write_text("{not json", encoding="utf-8")
    (bundle / "trades.jsonl").write_text("{bad\n", encoding="utf-8")
    data = build_backtest_compare(tmp_path)
    assert data["decision_ready"] is False
    assert data["manifest"]["status"] == MISSING
    assert data["trades"]["status"] == MISSING


def test_nav_compare_loaded_when_present(tmp_path):
    _make_bundle(tmp_path)
    nav_dir = tmp_path / "nav_compare"
    nav_dir.mkdir()
    (nav_dir / "summary.json").write_text(json.dumps({
        "generated_at": "2026-08-29", "base_date": "2022-01-04",
        "latest": "2026-08-28",
        "total_return_since_base": {"strategy_v5_valve": 1.05},
        "sim_live": {"return": 0.0062},
        "caliber": "kernel + band",
    }), encoding="utf-8")
    data = build_backtest_compare(tmp_path)
    assert data["nav_compare"]["status"] == "OK"
    assert data["nav_compare"]["total_return_since_base"]["strategy_v5_valve"] == 1.05


def test_year_compare_prefers_latest_window(tmp_path):
    _make_bundle(tmp_path)
    newer = tmp_path / "adhoc_backtest" / "year_compare_2022_2026.json"
    newer.write_text(json.dumps({
        "schema": "foundf.adhoc_year_compare.v1", "disclaimer": "延伸",
        "strategy": {"2026": {"return": 0.0693}}, "csi300": {}, "sp500": {},
        "nav_end": {},
    }), encoding="utf-8")
    data = build_backtest_compare(tmp_path)
    assert data["year_compare"]["source_file"] == "year_compare_2022_2026.json"
    assert "2026" in data["year_compare"]["strategy"]


def test_year_compare_prefers_2015_long_window_over_legacy_2022(tmp_path):
    _make_bundle(tmp_path)
    long_window = tmp_path / "adhoc_backtest" / "year_compare_2015_2026.json"
    long_window.write_text(json.dumps({
        "schema": "foundf.adhoc_year_compare.v2",
        "evaluation_start_year": 2015, "evaluation_end_year": 2026,
        "strategy": {"2015": {"return": 0.01}},
        "csi300": {}, "sp500": {},
        "dividend_low_vol_100": {"2015": {"return": 0.02}},
        "free_cash_flow": {"2015": {"return": 0.03}},
        "benchmark_metadata": {"sp500": {"return_type": "PRICE_RETURN"}},
        "period_summary": {"strategy": {"max_drawdown": -0.1}},
        "risk_free_metadata": {
            "status": "OK", "performance_tenor": "3M",
        },
        "rate_regime_shadow": {
            "status": "OK", "applied_to_weights": False,
            "latest": {"equity_risk_premium": 0.04},
        },
    }), encoding="utf-8")
    data = build_backtest_compare(tmp_path)
    yc = data["year_compare"]
    assert yc["source_file"] == "year_compare_2015_2026.json"
    assert yc["evaluation_start_year"] == 2015
    assert yc["dividend_low_vol_100"]["2015"]["return"] == 0.02
    assert yc["free_cash_flow"]["2015"]["return"] == 0.03
    assert yc["period_summary"]["strategy"]["max_drawdown"] == -0.1
    assert yc["risk_free_metadata"]["performance_tenor"] == "3M"
    assert yc["rate_regime_shadow"]["applied_to_weights"] is False


def test_year_compare_prefers_kernel_long_window(tmp_path):
    _make_bundle(tmp_path)
    legacy = tmp_path / "adhoc_backtest" / "year_compare_2015_2026.json"
    legacy.write_text(json.dumps({"mode": "legacy_v3", "strategy": {}}),
                      encoding="utf-8")
    kernel = tmp_path / "adhoc_backtest" / "year_compare_kernel_2015_2026.json"
    kernel.write_text(json.dumps({
        "mode": "kernel", "strategy": {"2015": {"return": 0.02}}
    }), encoding="utf-8")
    yc = build_backtest_compare(tmp_path)["year_compare"]
    assert yc["source_file"] == kernel.name
    assert yc["mode"] == "kernel"


def test_scheme_compare_missing_fails_closed(tmp_path):
    sc = build_backtest_compare(tmp_path)["scheme_compare"]
    assert sc["status"] == MISSING
    assert [o["key"] for o in sc["objects"]] == [
        "scheme_c", "scheme_d", "scheme_e", "sp500", "dividend_low_vol_100",
    ]
    assert all(o["status"] == MISSING for o in sc["objects"])
    assert all(o["nav_status"] == MISSING for o in sc["objects"])
    assert [f["label"] for f in sc["scheme_features"]] == [
        "方案A", "方案B", "方案C", "方案D", "方案E",
    ]


def test_scheme_compare_full_objects_ok(tmp_path):
    nav_dir = tmp_path / "nav_compare"
    nav_dir.mkdir()
    (nav_dir / "nav_series.json").write_text(json.dumps({
        "base_date": "2014-12-31",
        "days": ["2014-12-30", "2014-12-31", "2015-01-05", "2015-01-06"],
        "series": {
            "strategy_v5_valve": [0.99, 1.0, 1.01, 1.02],
            "sp500": [1.0, 1.0, 1.005, None],
            "dividend_low_vol_100": [1.0, 1.0, 1.002, 1.004],
        },
    }), encoding="utf-8")
    (tmp_path / "adhoc_backtest").mkdir()
    (tmp_path / "adhoc_backtest" / "year_compare_kernel_2015_2026.json").write_text(
        json.dumps({
            "mode": "kernel",
            "strategy": {"2015": {"return": 0.1}},
            "sp500": {"2015": {"return": 0.2}},
            "dividend_low_vol_100": {"2015": {"return": 0.05}},
            "period_summary": {
                "strategy": {"status": "OK", "annualized_return": 0.06},
                "sp500": {"status": "OK", "annualized_return": 0.08},
                "dividend_low_vol_100": {"status": "OK", "annualized_return": 0.05},
            },
        }),
        encoding="utf-8",
    )
    (tmp_path / "adhoc_backtest" / "scheme_d_nav_v1.json").write_text(json.dumps({
        "nav": [["2014-12-31", 1.0], ["2015-01-06", 1.03]],
        "full_period": {"status": "OK", "annualized_return": 0.07},
        "annual": {"2015": {"return": 0.03}},
    }), encoding="utf-8")
    (tmp_path / "adhoc_backtest" / "scheme_e_full_backtest_v1.json").write_text(
        json.dumps({
            "results": {"base": {
                "nav": [["2014-12-31", 1.0], ["2015-01-05", 1.011]],
                "full_period": {"status": "OK", "annualized_return": 0.11},
                "annual": {"2015": {"return": 0.04}},
            }},
        }),
        encoding="utf-8",
    )

    sc = build_backtest_compare(tmp_path)["scheme_compare"]
    assert sc["status"] == "OK"
    # 基期下限固定为 2015 评价窗口起点，更早的预热日全部砍掉
    assert sc["base_date"] == "2015-01-01"
    assert sc["days"] == ["2015-01-05", "2015-01-06"]
    by_key = {o["key"]: o for o in sc["objects"]}
    assert all(o["status"] == "OK" for o in sc["objects"])
    assert all(o["nav_status"] == "OK" for o in sc["objects"])
    # 全部对象在 2015 首个交易日归一为 1.0
    assert by_key["scheme_c"]["nav"] == [1.0, pytest.approx(1.02 / 1.01)]
    assert by_key["sp500"]["nav"] == [1.0, None]
    assert by_key["dividend_low_vol_100"]["nav"] == [1.0, pytest.approx(1.004 / 1.002)]
    assert by_key["scheme_d"]["nav"] == [None, 1.0]
    assert by_key["scheme_e"]["nav"] == [1.0, None]
    assert by_key["scheme_e"]["full_period"]["annualized_return"] == 0.11
    assert by_key["scheme_c"]["annual"]["2015"]["return"] == 0.1
    assert sc["scheme_features"][0]["version"] == "multifactor_v3_sim.5"
    assert sc["scheme_features"][1]["version"] == "multifactor_v5_valve.1"
