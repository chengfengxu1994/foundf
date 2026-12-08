"""factor_engine 测试：代理回退路径与口径来源（source）标记。

背景（2026-08-13 review 任务4）：value_pe/quality_roe 等因子名义上是
基本面因子，实际用价格/成交量代理计算。本文件验证：
- 代理因子声明 source='proxy'，名实相符因子为 'real'
- save()/compute_and_save() 写入 factor_daily 时携带 source 列
- 代理回退路径（历史不足 → 中性 0.5 / 无数据 → None 不落库）
- 旧库缺 source 列时 FactorRegistry 自动补列，历史行保持 NULL
- investment_gate 证据文本标注代理口径；VALUATION 检查经因子名换算
  后真实生效（2026-08-13 根治：此前类名键匹配 value_ 前缀恒 SKIP）

注意：本文件测的是 ``factor_engine.FactorRegistry``，与
``quant_strategy.FactorEngine`` 是两回事（同名陷阱）。
"""

from datetime import date, timedelta

import pytest

from foundf_db import Warehouse
from factor_engine import FactorRegistry

PROXY_FACTORS = {
    "value_pe", "value_pb", "value_fcf_yield",
    "quality_roe", "quality_cashflow", "growth_revenue",
}
REAL_FACTORS = {
    "growth_momentum", "momentum_3m", "momentum_6m",
    "risk_volatility", "risk_max_drawdown",
}


def _make_warehouse(tmp_path) -> Warehouse:
    wh = Warehouse(tmp_path / "factor_test.duckdb")
    wh.execute("""
        CREATE TABLE IF NOT EXISTS daily_price (
            date DATE NOT NULL,
            symbol VARCHAR NOT NULL,
            close DOUBLE NOT NULL,
            volume DOUBLE,
            UNIQUE (symbol, date)
        )
    """)
    return wh


def _seed_bars(wh: Warehouse, symbol: str, n: int = 260,
               start: float = 10.0, drift: float = 0.001) -> None:
    """合成缓涨日线序列。"""
    day = date(2025, 1, 1)
    price = start
    rows = []
    for i in range(n):
        price *= (1 + drift)
        rows.append({"date": str(day + timedelta(days=i)), "symbol": symbol,
                     "close": round(price, 4), "volume": 1e6})
    wh.insert("daily_price", rows)


@pytest.fixture()
def registry(tmp_path):
    wh = _make_warehouse(tmp_path)
    _seed_bars(wh, "TEST")
    reg = FactorRegistry(wh)
    yield reg
    wh.close()


def test_factor_sources_split_real_and_proxy(registry):
    """注册表口径划分：价格代理因子标 proxy，动量/风险类名实相符标 real。"""
    sources = registry.factor_sources()
    assert set(sources) == PROXY_FACTORS | REAL_FACTORS
    for name in PROXY_FACTORS:
        assert sources[name] == "proxy", f"{name} 实为价格代理，必须标 proxy"
    for name in REAL_FACTORS:
        assert sources[name] == "real", f"{name} 名实相符，应标 real"


def test_save_writes_source_column(registry):
    """save() 落库 factor_daily 时携带口径来源。"""
    factor = registry.get_factor("ValuePE")
    value = factor.calculate("TEST")
    assert value is not None
    factor.save("TEST", value, "2026-08-12")
    rows = registry.warehouse.query(
        "SELECT factor_name, value, source FROM factor_daily "
        "WHERE symbol = 'TEST' AND date = '2026-08-12'")
    assert len(rows) == 1
    assert rows[0]["factor_name"] == "value_pe"
    assert rows[0]["source"] == "proxy"


def test_value_pe_proxy_fallback_short_history(tmp_path):
    """代理回退路径：历史不足 60 行 → 中性 0.5；完全无数据 → None 不落库。"""
    wh = _make_warehouse(tmp_path)
    _seed_bars(wh, "SHORT", n=30)
    reg = FactorRegistry(wh)
    factor = reg.get_factor("ValuePE")
    assert factor.source == "proxy"
    assert factor.calculate("SHORT") == 0.5  # 不足 60 行的中性回退
    assert factor.calculate("NODATA") is None
    factor.save("NODATA", factor.calculate("NODATA"), "2026-08-12")
    rows = wh.query("SELECT 1 FROM factor_daily WHERE symbol = 'NODATA'")
    assert rows == []  # None 值不落库
    wh.close()


def test_compute_and_save_records_sources(registry):
    """compute_and_save 每行带 source，且诊断计数/last_sources 可查。"""
    results = registry.compute_all("TEST")
    assert results  # 260 行数据足够产出全部因子
    registry.compute_and_save("TEST", "2026-08-12")
    rows = registry.warehouse.query(
        "SELECT factor_name, source FROM factor_daily WHERE symbol = 'TEST'")
    by_name = {r["factor_name"]: r["source"] for r in rows}
    # factor_daily 落 factor.name，factor_sources() 同口径
    declared = registry.factor_sources()  # {factor.name: source}
    assert set(by_name) <= set(declared)
    for name, src in by_name.items():
        assert src == declared[name]
    # 落库行数与 compute_all 产出一致（compute_all 以类名为键，经换算后应一一对应）
    name_by_cls = {c: registry.get_factor(c).name for c in results}
    assert set(by_name) == {name_by_cls[c] for c in results}
    # last_sources 以类名为键（与 compute_all 返回一致）
    cls_sources = registry.last_sources("TEST")
    assert set(cls_sources) == set(results)
    assert {name_by_cls[c]: s for c, s in cls_sources.items()} == by_name
    # 诊断计数覆盖已产出的全部因子
    stats = registry.source_stats
    assert stats["real"] + stats["proxy"] >= len(results)
    assert stats["proxy"] > 0  # 当前价值/质量类全是代理


def test_registry_migrates_legacy_factor_daily(tmp_path):
    """旧库 factor_daily 无 source 列：自动补列，历史行保持 NULL（口径未知）。"""
    wh = _make_warehouse(tmp_path)
    _seed_bars(wh, "TEST")
    wh.execute("""
        CREATE TABLE factor_daily (
            date DATE NOT NULL,
            symbol VARCHAR NOT NULL,
            factor_name VARCHAR NOT NULL,
            value DOUBLE NOT NULL,
            UNIQUE (date, symbol, factor_name)
        )
    """)
    wh.execute("INSERT INTO factor_daily VALUES "
               "('2026-08-01', 'TEST', 'value_pe', 0.5)")
    reg = FactorRegistry(wh)
    cols = {r["column_name"] for r in wh.query(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'factor_daily'")}
    assert "source" in cols
    legacy = wh.query("SELECT source FROM factor_daily WHERE date = '2026-08-01'")
    assert legacy[0]["source"] is None  # 历史行不回填冒充
    reg.get_factor("ValuePE").save("TEST", 0.6, "2026-08-12")
    new_row = wh.query("SELECT source FROM factor_daily WHERE date = '2026-08-12'")
    assert new_row[0]["source"] == "proxy"
    wh.close()


def test_gate_valuation_check_is_live_with_proxy_annotation(registry):
    """investment_gate 估值检查真实生效（类名键 → 因子名换算），并标注代理口径。"""
    from portfolio_manager.investment_gate import InvestmentGate

    gate = InvestmentGate.__new__(InvestmentGate)
    gate._factor_registry = registry
    valuation, rank = gate._check_factors("TEST")
    # 估值检查不再恒 SKIP：价值类因子（value_pe/value_pb/value_fcf_yield）
    # 经 factor.name 换算后必须被识别
    assert valuation["result"] in ("OK", "WARN")
    assert valuation["penalty"] in (0.0, 0.10)
    assert "估值因子分" in valuation["detail"]
    # 当前价值类全是价格代理，证据必须如实标注
    assert "价格代理口径" in valuation["detail"]
    # 综合排名：混合 real/proxy，证据标注代理占比
    assert "价格代理口径因子" in rank["detail"]
    assert rank["result"] in ("OK", "WARN")
    assert rank["penalty"] in (0.0, 0.10)


def test_gate_valuation_skips_only_when_value_factors_missing(registry):
    """价值类因子全部计算失败时 VALUATION 才 SKIP（不再是恒 SKIP）。"""
    from portfolio_manager.investment_gate import InvestmentGate

    gate = InvestmentGate.__new__(InvestmentGate)
    gate._factor_registry = registry
    # NODATA 无任何行情：compute_all 为空，估值+排名都 SKIP
    valuation, rank = gate._check_factors("NODATA")
    assert valuation["result"] == "SKIP"
    assert rank["result"] == "SKIP"
