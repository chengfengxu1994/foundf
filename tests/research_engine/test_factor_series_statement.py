"""测试 research_engine 真基本面因子（financial_statement PIT 对齐）。

核心保证：采样日 t 只能看到 filed_at <= t 的最新一期财报，
披露日之前的日期必须沿用旧期，无任何财报可见日记 NaN（不参与截面）。
"""

from __future__ import annotations

from datetime import date

from foundf_db.warehouse import Warehouse
from research_engine.factor_series import FACTOR_DEFS, FactorSeriesBuilder


def _warehouse(tmp_path):
    wh = Warehouse(tmp_path / "finance.duckdb")
    wh.init()
    return wh


def _load_prices(wh, symbol: str, closes: list[tuple[str, float]]):
    wh.insert("daily_price", [
        {"date": d, "symbol": symbol, "close": c, "source": "test"}
        for d, c in closes
    ])


def _load_statements(wh, symbol: str, rows: list[dict]):
    for r in rows:
        r.setdefault("symbol", symbol)
        r.setdefault("report_type", "Q")
        r.setdefault("source", "test")
    wh.insert("financial_statement", rows)


def test_statement_pit_alignment_uses_filed_at(tmp_path):
    wh = _warehouse(tmp_path)
    _load_prices(wh, "600001", [
        ("2026-01-05", 10.0), ("2026-02-02", 10.5),
        ("2026-03-02", 11.0), ("2026-05-04", 11.5), ("2026-06-01", 12.0),
    ])
    _load_statements(wh, "600001", [
        # 2025 年报，2026-02-15 披露 → 2 月不可见，3 月起可见
        {"report_date": "2025-12-31", "filed_at": "2026-02-15",
         "roe": 0.10, "cfo_to_np": 1.2, "profit_growth": 0.05},
        # 2026 一季报，2026-04-28 披露 → 5 月起替换为最新期
        {"report_date": "2026-03-31", "filed_at": "2026-04-28",
         "roe": 0.12, "cfo_to_np": 0.8, "profit_growth": 0.20},
    ])

    data = FactorSeriesBuilder(wh).build()
    fv = data["factor_values"]

    # 1 月：披露日前，无任何可见财报 → 缺席
    assert "600001" not in fv["quality_roe_real"].get(date(2026, 1, 5), {})
    # 2 月 2 日：年报 2 月 15 日才披露 → 仍缺席
    assert "600001" not in fv["quality_roe_real"].get(date(2026, 2, 2), {})
    # 3 月起：年报可见
    assert fv["quality_roe_real"][date(2026, 3, 2)]["600001"] == 0.10
    assert fv["accrual_cfo_np"][date(2026, 3, 2)]["600001"] == 1.2
    assert fv["growth_profit_yoy"][date(2026, 3, 2)]["600001"] == 0.05
    # 4 月 28 日披露一季报 → 5 月采样日切换到最新期
    assert fv["quality_roe_real"][date(2026, 5, 4)]["600001"] == 0.12
    assert fv["growth_profit_yoy"][date(2026, 6, 1)]["600001"] == 0.20


def test_statement_rows_without_filed_at_skipped(tmp_path):
    wh = _warehouse(tmp_path)
    _load_prices(wh, "600001", [("2026-01-05", 10.0), ("2026-02-02", 10.5)])
    _load_statements(wh, "600001", [
        # filed_at NULL（旧 CSV 迁移行）→ PIT 不安全，必须跳过
        {"report_date": "2025-12-31", "filed_at": None, "roe": 0.30},
    ])

    data = FactorSeriesBuilder(wh).build()
    assert data["factor_values"]["quality_roe_real"] == {}


def test_empty_statement_table_gracefully_skips(tmp_path):
    wh = _warehouse(tmp_path)
    _load_prices(wh, "600001", [("2026-01-05", 10.0)])

    data = FactorSeriesBuilder(wh).build()
    assert data["dates"]
    for name in ("quality_roe_real", "accrual_cfo_np", "growth_profit_yoy"):
        assert data["factor_values"][name] == {}


def test_statement_factor_defs_registered():
    for name, key in (("quality_roe_real", "roe"),
                      ("accrual_cfo_np", "cfo_to_np"),
                      ("growth_profit_yoy", "profit_growth")):
        assert FACTOR_DEFS[name][3] == key
        assert FACTOR_DEFS[name][2] is False  # 不是价格代理
