from __future__ import annotations

import numpy as np
import pytest

from risk_engine import RiskEngine


class SyntheticDataProvider:
    def __init__(self, closes=None, events=None, positions=None):
        self.closes = closes or {}
        self.events = events or []
        self.positions = positions or []

    def daily_bars(self, symbols):
        return [
            {"date": f"2024-01-{index:02d}", "close": float(close), "volume": 1000}
            for index, close in enumerate(self.closes.get(symbols[0], []), start=1)
        ]

    def news_events(self, limit=50):
        return list(self.events)[:limit]

    def portfolio_positions(self):
        return list(self.positions)


def test_no_market_data_degrades_to_explicit_neutral_risk():
    report = RiskEngine(SyntheticDataProvider()).assess_stock("MISSING")
    assert report.total_risk == 50
    assert report.reasons == ["数据不足"]


def test_uptrend_has_lower_trend_risk_than_downtrend():
    rising = np.linspace(10, 20, 300)
    falling = np.linspace(20, 10, 300)
    provider = SyntheticDataProvider({"UP": rising, "DOWN": falling})
    engine = RiskEngine(provider)
    up = engine.assess_stock("UP")
    down = engine.assess_stock("DOWN")
    assert up.trend_risk == 20
    assert down.trend_risk >= 70
    assert down.total_risk > up.total_risk


def test_volatility_ratio_and_negative_news_are_quantified():
    closes = np.r_[np.full(260, 10.0), np.full(40, 10.0)]
    closes[-5:] = [10.1, 9.8, 10.3, 9.7, 10.2]
    provider = SyntheticDataProvider({
        "SYNTH": closes,
    }, events=[
        {"symbol": "SYNTH", "title": "监管处罚与风险警示", "content": "立案调查"},
        {"symbol": "OTHER", "title": "减持", "content": "不应计入"},
        {"symbol": "SYNTH", "title": "常规经营公告", "content": "无负面事件"},
    ])
    report = RiskEngine(provider).assess_stock("SYNTH")
    assert report.volatility_risk >= 50
    assert report.news_risk == pytest.approx(50)
    assert "近期存在负面新闻事件" in report.reasons
    assert report.total_risk > 0


def test_short_history_uses_bounded_fallbacks():
    closes = np.array([10.0, 10.1, 10.2])
    report = RiskEngine(SyntheticDataProvider({"SHORT": closes})).assess_stock("SHORT")
    assert report.valuation_risk == 50
    assert report.volatility_risk == 50
    assert report.trend_risk == 50
    assert report.news_risk == 0


def test_portfolio_concentration_and_report_rendering():
    closes = np.linspace(10, 15, 300)
    positions = [
        {"symbol": "A", "name": "A", "shares": 80, "current_price": 10},
        {"symbol": "B", "name": "B", "shares": 20, "current_price": 10},
    ]
    provider = SyntheticDataProvider(
        {"A": closes, "B": closes},
        positions=positions,
        events=[{"symbol": "A", "title": "退市风险警示", "content": "监管处罚"}],
    )
    report = RiskEngine(provider).assess_portfolio()
    assert report.top_risks[0].concentration_boost > 0
    assert any("单标集中度" in warning for warning in report.warnings)
    assert report.risk_level in {"medium", "high", "extreme"}
    rendered = RiskEngine.format_report(report)
    assert "风险控制报告" in rendered
    assert "组合风险等级" in rendered


def test_empty_portfolio_is_reported_without_invented_positions():
    report = RiskEngine(SyntheticDataProvider()).assess_portfolio()
    assert report.market_risk == 0
    assert report.risk_level == "low"
    assert report.warnings == ["暂无持仓"]
