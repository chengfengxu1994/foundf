from __future__ import annotations

from datetime import date, datetime, timezone

from portfolio_manager.valuation import QuoteObservation, resolve_valuation


NOW = datetime(2026, 7, 23, 7, 0, tzinfo=timezone.utc)


def quote(
    price=10.0,
    *,
    source="primary",
    price_date="2026-07-23",
    realtime=False,
    status="ACTIVE",
):
    return QuoteObservation(
        symbol="AAA",
        price=price,
        currency="CNY",
        price_date=price_date,
        observed_at=NOW.isoformat(),
        source=source,
        realtime=realtime,
        instrument_status=status,
    )


def test_realtime_primary_is_explicit():
    result = resolve_valuation(
        "AAA",
        lambda _: quote(realtime=True),
        latest_trading_date=date(2026, 7, 23),
        now=NOW,
    )
    assert result["freshness"] == "REALTIME"
    assert result["source_tier"] == "PRIMARY"
    assert result["stale"] is False


def test_network_failure_uses_backup_and_records_attempt():
    def offline(_):
        raise ConnectionError("offline")

    result = resolve_valuation(
        "AAA",
        offline,
        [lambda _: quote(source="backup")],
        latest_trading_date=date(2026, 7, 23),
        now=NOW,
    )
    assert result["price"] == 10
    assert result["source_tier"] == "BACKUP"
    assert result["degraded"] is True
    assert result["attempts"][0]["valid"] is False


def test_all_sources_missing_never_returns_zero():
    result = resolve_valuation(
        "AAA",
        lambda _: None,
        [lambda _: quote(price=None)],
        lambda _: None,
        now=NOW,
    )
    assert result["price"] is None
    assert result["freshness"] == "VALUATION_MISSING"
    assert result["degradation_reason"] == "ALL_QUOTE_SOURCES_FAILED"


def test_suspended_security_uses_last_close_as_degraded_value():
    result = resolve_valuation(
        "AAA",
        lambda _: quote(status="SUSPENDED", price_date="2026-07-20"),
        latest_trading_date=date(2026, 7, 23),
        now=NOW,
    )
    assert result["freshness"] == "T_CLOSE"
    assert result["stale"] is True
    assert "SUSPENDED_LAST_CLOSE" in result["degradation_reason"]


def test_delisted_without_reference_is_missing():
    result = resolve_valuation(
        "AAA",
        lambda _: QuoteObservation(
            symbol="AAA",
            price=None,
            currency="CNY",
            price_date=None,
            observed_at=NOW.isoformat(),
            source="exchange",
            instrument_status="DELISTED",
        ),
        now=NOW,
    )
    assert result["freshness"] == "VALUATION_MISSING"
    assert result["price"] is None


def test_fund_nav_not_updated_is_t_close_and_stale():
    result = resolve_valuation(
        "AAA",
        lambda _: quote(status="NAV_PENDING", price_date="2026-07-22"),
        latest_trading_date=date(2026, 7, 23),
        now=NOW,
    )
    assert result["freshness"] == "T_CLOSE"
    assert result["stale"] is True
    assert "FUND_NAV_NOT_UPDATED" in result["degradation_reason"]
