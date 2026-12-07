import numpy as np
import pytest

from quant_strategy import FactorConfig, FactorEngine
from quant_strategy import kernel


def test_momentum_matches_hand_calculation():
    closes = np.linspace(100.0, 162.0, 63)
    expected = min(1.0, (0.62 / 0.30) * 0.40)
    assert kernel._momentum_score(closes) == pytest.approx(expected)


def test_constant_prices_have_neutral_beta_and_no_drawdown():
    factors, source = kernel.score_symbol(
        np.full(130, 10.0), (10.0, 1.0), None, FactorConfig()
    )
    assert source == "real"
    assert factors["value"] == 1.0
    assert factors["risk"] == pytest.approx(0.9)
    assert factors["volatility"] == 0.0


def test_value_proxy_and_negative_pe_are_explicit():
    closes = np.full(60, 10.0)
    proxy, proxy_source = kernel.score_symbol(closes, None, None, FactorConfig())
    assert proxy_source == "proxy"
    assert proxy["value"] == 0.5
    real, real_source = kernel.score_symbol(closes, (-10.0, None), None, FactorConfig())
    assert real_source == "real"
    assert real["value"] == 0.0


def test_weights_respect_budget_cap_and_cash_identity():
    factors = {
        symbol: {
            "value": index / 4,
            "quality": index / 4,
            "growth": index / 4,
            "momentum": index / 4,
            "risk": index / 4,
            "volatility": 0.1,
            "downside_vol": 0.1,
            "last_price": 10.0,
        }
        for index, symbol in enumerate(("A", "B", "C", "D"), start=1)
    }
    scores = kernel.cross_sectional_scores(factors, FactorConfig())
    config = FactorConfig(top_n=2, max_weight=0.6, min_budget=0.5)
    rng = np.random.default_rng(7)
    returns = {symbol: rng.normal(0, 0.01, 62) for symbol in factors}
    result = kernel.weights_from_scores(scores, factors, returns, config)
    weights = result["weights"]
    equities = [value for symbol, value in weights.items() if symbol != "CASH"]
    assert max(equities) <= config.max_weight
    assert sum(equities) == pytest.approx(result["diagnostics"]["risk_budget"])
    assert sum(weights.values()) == pytest.approx(1.0)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), 0.0, -2.0])
def test_kernel_rejects_invalid_prices(bad):
    closes = np.full(130, 10.0)
    closes[-1] = bad
    with pytest.raises(ValueError, match="finite and positive"):
        kernel.score_symbol(closes, None, None, FactorConfig())


class InvalidPriceProvider:
    def daily_bars(self, symbols):
        closes = np.full(130, 10.0)
        if symbols[0] == "BAD":
            closes[-1] = float("nan")
        return [{"close": float(value), "volume": 1.0} for value in closes]

    def latest_daily_basic(self, symbols):
        return []

    def stock_basic(self, symbol):
        return {}


def test_stateful_engine_excludes_invalid_symbol():
    engine = FactorEngine(InvalidPriceProvider())
    assert set(engine.compute_all(["BAD", "GOOD"])) == {"GOOD"}
