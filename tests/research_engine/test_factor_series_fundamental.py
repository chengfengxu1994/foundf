"""测试 research_engine 真基本面因子（daily_basic 对齐与取值）。"""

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


def _load_basic(wh, symbol: str, rows: list[dict]):
    for r in rows:
        r.setdefault("symbol", symbol)
    wh.insert("daily_basic", rows)


def test_fundamental_factors_aligned_to_price_dates(tmp_path):
    wh = _warehouse(tmp_path)
    _load_prices(wh, "600001", [
        ("2026-01-05", 10.0), ("2026-01-06", 10.5),
        ("2026-02-02", 11.0),
    ])
    _load_basic(wh, "600001", [
        {"date": "2026-01-05", "pe_ttm": 10.0, "pb": 2.0, "turnover_rate": 3.0},
        # 负 PE / 零 PB / 缺失换手率 → 当日三个基本面因子都应缺席
        {"date": "2026-02-02", "pe_ttm": -5.0, "pb": 0.0, "turnover_rate": None},
    ])

    data = FactorSeriesBuilder(wh).build()
    fv = data["factor_values"]

    jan = date(2026, 1, 5)
    assert fv["value_ep"][jan]["600001"] == 0.1
    assert fv["value_bp"][jan]["600001"] == 0.5
    assert fv["low_turnover"][jan]["600001"] == -3.0

    feb = date(2026, 2, 2)
    for name in ("value_ep", "value_bp", "low_turnover"):
        assert "600001" not in fv[name].get(feb, {})


def test_symbol_without_daily_basic_only_has_price_factors(tmp_path):
    wh = _warehouse(tmp_path)
    _load_prices(wh, "600001", [("2026-01-05", 10.0)])
    _load_prices(wh, "600002", [("2026-01-05", 20.0)])
    _load_basic(wh, "600001", [
        {"date": "2026-01-05", "pe_ttm": 8.0, "pb": 1.0, "turnover_rate": 1.0},
    ])

    data = FactorSeriesBuilder(wh).build()
    fv = data["factor_values"]
    jan = date(2026, 1, 5)
    assert fv["value_ep"][jan]["600001"] == 0.125
    assert "600002" not in fv["value_ep"].get(jan, {})
    # 价格因子对两只都可用（momentum_3m 历史不足返回 None，用 low_vol 之外的
    # 水平类验证不合适，这里直接验证价格序列存在即可）
    assert "600002" in data["prices"]


def test_empty_daily_basic_table_gracefully_skips_fundamentals(tmp_path):
    wh = _warehouse(tmp_path)
    _load_prices(wh, "600001", [("2026-01-05", 10.0)])

    data = FactorSeriesBuilder(wh).build()
    assert data["dates"]
    for name in ("value_ep", "value_bp", "low_turnover"):
        assert data["factor_values"][name] == {}


def test_factor_defs_input_keys_registered():
    assert FACTOR_DEFS["value_ep"][3] == "ep"
    assert FACTOR_DEFS["value_bp"][3] == "bp"
    assert FACTOR_DEFS["low_turnover"][3] == "turnover"
    # 新因子不是价格代理
    assert FACTOR_DEFS["value_ep"][2] is False
    assert FACTOR_DEFS["low_turnover"][2] is False
