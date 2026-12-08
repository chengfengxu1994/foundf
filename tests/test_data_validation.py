from dataclasses import replace

import pytest

from data_provider.base import DailyPrice
from data_provider.validator import DataValidator


def price(**overrides):
    value = DailyPrice(
        date="2024-01-02",
        symbol="SYNTH",
        open=100.0,
        high=102.0,
        low=99.0,
        close=101.0,
        volume=1000.0,
        amount=101000.0,
    )
    return replace(value, **overrides)


def test_valid_prices_pass():
    result = DataValidator().validate_daily_prices(
        [price(), price(date="2024-01-03", close=101.5)], "synthetic"
    )
    assert result.status == "healthy"
    assert result.errors == []
    assert result.total > 0


def test_empty_input_fails_closed():
    result = DataValidator().validate_daily_prices([], "synthetic")
    assert result.status == "error"
    assert result.failed == 1


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 0.0, -1.0])
def test_nonfinite_or_nonpositive_close_is_rejected(value):
    result = DataValidator().validate_daily_prices([price(close=value)], "synthetic")
    assert result.status == "error"
    assert any("价格" in message for message in result.errors)


def test_non_numeric_fields_return_errors_instead_of_crashing():
    result = DataValidator().validate_daily_prices(
        [price(close="not-a-number", volume="unknown")], "synthetic"
    )
    assert result.status == "error"
    assert any("有限数值" in message for message in result.errors)


def test_invalid_date_is_rejected_instead_of_ignored():
    result = DataValidator().validate_daily_prices([price(date="not-a-date")], "synthetic")
    assert result.status == "error"
    assert any("日期" in message for message in result.errors)


def test_future_duplicate_and_ohlc_problems_are_disclosed():
    result = DataValidator().validate_daily_prices(
        [
            price(date="2999-01-01"),
            price(date="2999-01-01", high=90.0),
        ],
        "synthetic",
    )
    assert result.status == "error"
    assert any("未来日期" in message for message in result.errors)
    assert any("重复日期" in message for message in result.warnings)
    assert any("OHLC" in message for message in result.warnings)
