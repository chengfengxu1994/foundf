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


def test_aligned_beta_uses_only_shared_dates_and_consecutive_returns():
    asset = [("2024-01-01", 10.0), ("2024-01-02", 11.0),
             ("2024-01-03", 12.1), ("2024-01-04", 13.31),
             ("2024-01-05", 14.2)]
    benchmark = [("2024-01-02", 20.0), ("2024-01-03", 22.0),
                 ("2024-01-04", 23.1), ("2024-01-05", 24.5),
                 ("2024-01-06", 26.4)]
    shared_asset = np.array([11.0, 12.1, 13.31, 14.2])
    shared_benchmark = np.array([20.0, 22.0, 23.1, 24.5])
    asset_returns = np.diff(shared_asset) / shared_asset[:-1]
    benchmark_returns = np.diff(shared_benchmark) / shared_benchmark[:-1]
    # OLS slope on paired returns. The common covariance/variance divisor cancels.
    asset_dev = asset_returns - asset_returns.mean()
    benchmark_dev = benchmark_returns - benchmark_returns.mean()
    expected = np.dot(asset_dev, benchmark_dev) / np.dot(benchmark_dev, benchmark_dev)
    assert kernel.aligned_beta_from_closes(asset, benchmark) == pytest.approx(expected)


def test_aligned_beta_rejects_duplicate_or_invalid_prices():
    with pytest.raises(ValueError, match="duplicate"):
        kernel.aligned_beta_from_closes(
            [("2024-01-01", 10.0), ("2024-01-01", 11.0)], []
        )
    with pytest.raises(ValueError, match="finite and positive"):
        kernel.aligned_beta_from_closes(
            [("2024-01-01", float("nan"))], []
        )


def test_aligned_beta_requires_shared_history_and_nonzero_variance():
    assert kernel.aligned_beta_from_closes([], []) is None
    closes = [(f"2024-01-0{index}", 10.0) for index in range(1, 5)]
    assert kernel.aligned_beta_from_closes(closes, closes) is None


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
