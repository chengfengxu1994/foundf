"""Validation contract for externally prepared daily portfolio snapshots."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo


SUPPORTED_CURRENCIES = {"CNY", "HKD", "USD"}
READY_STATUS = "READY"
SHANGHAI = ZoneInfo("Asia/Shanghai")
# 单一实时窗口：daily / review / dashboard / health 共用，不再各自定义 3/7 天。
LIVE_SNAPSHOT_MAX_AGE_DAYS = 3
COMPLETE_ACCOUNT_SCOPE = "ALL_APPROVED_ACCOUNTS"
# 采集端时钟允许的前置量；超过即视为未来时间戳。
CAPTURE_CLOCK_SKEW = timedelta(minutes=5)


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def _close(left: float, right: float, absolute: float = 1.0) -> bool:
    return abs(left - right) <= max(absolute, abs(right) * 0.002)


def validate_daily_position_update(
    payload: Mapping[str, Any],
    reconciliation_tolerance_cny: float = 10.0,
    *,
    today: date | None = None,
    max_age_days: int | None = None,
) -> dict[str, Any]:
    """Validate totals, dates, currencies and FX conversion without guessing.

    ``max_age_days`` adds a quality flag for stale snapshots.  It is opt-in so
    historical contract fixtures stay deterministic; callers that feed live
    valuation (daily pipeline, dashboard) pass it explicitly.
    """

    errors: list[str] = []
    warnings: list[str] = []
    if payload.get("schema_version") != "foundf.daily_position.v1":
        errors.append("SCHEMA_VERSION_INVALID")
    try:
        as_of = date.fromisoformat(str(payload.get("as_of", ""))[:10])
    except ValueError:
        as_of = None
        errors.append("AS_OF_INVALID")
    if payload.get("base_currency") != "CNY":
        errors.append("BASE_CURRENCY_MUST_BE_CNY")

    reference_date = today or date.today()
    as_of_age_days = (
        (reference_date - as_of).days if as_of is not None else None
    )
    stale = bool(
        as_of_age_days is not None
        and max_age_days is not None
        and as_of_age_days > max_age_days
    )
    if stale:
        warnings.append(
            f"STALE_SNAPSHOT:as_of={as_of.isoformat()},age_days={as_of_age_days}"
        )

    positions = payload.get("positions")
    cash_balances = payload.get("cash_balances")
    totals = payload.get("totals")
    if not isinstance(positions, list):
        positions = []
        errors.append("POSITIONS_INVALID")
    if not isinstance(cash_balances, list):
        cash_balances = []
        errors.append("CASH_BALANCES_INVALID")
    if not isinstance(totals, Mapping):
        totals = {}
        errors.append("TOTALS_INVALID")

    seen: set[str] = set()
    position_sum = 0.0
    priced_count = 0
    for index, row in enumerate(positions):
        prefix = f"POSITION_{index}"
        if not isinstance(row, Mapping):
            errors.append(f"{prefix}_INVALID")
            continue
        symbol = str(row.get("symbol", "")).strip()
        if not symbol:
            errors.append(f"{prefix}_SYMBOL_MISSING")
        elif symbol in seen:
            errors.append(f"{prefix}_SYMBOL_DUPLICATE")
        seen.add(symbol)
        currency = str(row.get("currency", "")).upper()
        if currency not in SUPPORTED_CURRENCIES:
            errors.append(f"{prefix}_CURRENCY_INVALID")
        shares = _number(row.get("shares"))
        price = _number(row.get("close_price_native"))
        fx = _number(row.get("fx_to_cny"))
        value_native = _number(row.get("market_value_native"))
        value_cny = _number(row.get("market_value_cny"))
        if any(value is None for value in (shares, price, fx, value_native, value_cny)):
            errors.append(f"{prefix}_VALUATION_MISSING")
            continue
        assert shares is not None and price is not None and fx is not None
        assert value_native is not None and value_cny is not None
        if shares < 0 or price <= 0 or fx <= 0 or value_native < 0 or value_cny < 0:
            errors.append(f"{prefix}_VALUATION_NON_POSITIVE")
            continue
        if currency == "CNY" and not _close(fx, 1.0, absolute=0.000001):
            errors.append(f"{prefix}_CNY_FX_MUST_EQUAL_ONE")
        if not _close(value_native, shares * price):
            errors.append(f"{prefix}_NATIVE_VALUE_MISMATCH")
        if not _close(value_cny, value_native * fx):
            errors.append(f"{prefix}_CNY_VALUE_MISMATCH")
        try:
            price_date = date.fromisoformat(str(row.get("price_date", ""))[:10])
            if as_of and price_date > as_of:
                errors.append(f"{prefix}_PRICE_DATE_AFTER_AS_OF")
        except ValueError:
            errors.append(f"{prefix}_PRICE_DATE_INVALID")
        if not row.get("price_source"):
            errors.append(f"{prefix}_PRICE_SOURCE_MISSING")
        if not row.get("fx_source"):
            errors.append(f"{prefix}_FX_SOURCE_MISSING")
        try:
            datetime_value = str(row.get("fx_timestamp", ""))
            if "T" not in datetime_value:
                raise ValueError
            # 这里只验证 ISO-8601 结构；时区是否符合来源由采集层继续检查。
            from datetime import datetime

            datetime.fromisoformat(datetime_value.replace("Z", "+00:00"))
        except ValueError:
            errors.append(f"{prefix}_FX_TIMESTAMP_INVALID")
        position_sum += value_cny
        priced_count += 1

    cash_sum = 0.0
    for index, row in enumerate(cash_balances):
        prefix = f"CASH_{index}"
        if not isinstance(row, Mapping):
            errors.append(f"{prefix}_INVALID")
            continue
        currency = str(row.get("currency", "")).upper()
        native = _number(row.get("balance_native"))
        fx = _number(row.get("fx_to_cny"))
        value_cny = _number(row.get("balance_cny"))
        if currency not in SUPPORTED_CURRENCIES:
            errors.append(f"{prefix}_CURRENCY_INVALID")
        if any(value is None for value in (native, fx, value_cny)):
            errors.append(f"{prefix}_VALUATION_MISSING")
            continue
        assert native is not None and fx is not None and value_cny is not None
        if fx <= 0 or not _close(value_cny, native * fx):
            errors.append(f"{prefix}_CNY_VALUE_MISMATCH")
        if currency == "CNY" and not _close(fx, 1.0, absolute=0.000001):
            errors.append(f"{prefix}_CNY_FX_MUST_EQUAL_ONE")
        if not row.get("fx_source"):
            errors.append(f"{prefix}_FX_SOURCE_MISSING")
        try:
            datetime_value = str(row.get("fx_timestamp", ""))
            if "T" not in datetime_value:
                raise ValueError
            from datetime import datetime

            datetime.fromisoformat(datetime_value.replace("Z", "+00:00"))
        except ValueError:
            errors.append(f"{prefix}_FX_TIMESTAMP_INVALID")
        cash_sum += value_cny

    stated_positions = _number(totals.get("positions_market_value_cny"))
    stated_cash = _number(totals.get("cash_cny"))
    stated_total = _number(totals.get("total_asset_cny"))
    if stated_positions is None or not _close(stated_positions, position_sum):
        errors.append("POSITIONS_TOTAL_MISMATCH")
    if stated_cash is None or not _close(stated_cash, cash_sum):
        errors.append("CASH_TOTAL_MISMATCH")
    # 「在途资金」（逆回购质押本金、当日买入待交收）是账户真实资产但既不是
    # 可用现金也不是持仓市值。券商自报总资产包含它，因此自算总额必须把它
    # 显式相加，否则 2026-11-18 起 146,000 元在途会让本函数恒定报
    # TOTAL_ASSET_MISMATCH（daily 的 portfolio 步骤连续 BLOCKED_DATA）。
    # 缺省 0 保持历史合同样本的语义不变；给了就必须是非负数。
    in_flight = _number(totals.get("in_flight_cny"))
    if in_flight is None:
        in_flight = 0.0
    if in_flight < 0:
        errors.append("IN_FLIGHT_NEGATIVE")
        in_flight = 0.0
    calculated_total = position_sum + cash_sum + in_flight
    if stated_total is None or not _close(stated_total, calculated_total):
        errors.append("TOTAL_ASSET_MISMATCH")

    broker_total = _number(totals.get("broker_total_asset_cny"))
    difference = _number(totals.get("reconciliation_difference_cny"))
    if broker_total is None:
        errors.append("BROKER_TOTAL_MISSING")
    elif stated_total is not None:
        calculated_difference = stated_total - broker_total
        if difference is None or not _close(
            difference, calculated_difference, absolute=0.01
        ):
            errors.append("RECONCILIATION_DIFFERENCE_MISMATCH")
        # 容差必须随持仓的「价格最小变动」规模放大，而不是固定 10 元：
        # 东方财富持仓行的人民币折算价只显示 3 位小数，159800 股的 ETF
        # 每 0.001 元就是 159.8 元。2026-11-03 实测盘中差额 −131~+54 元、
        # 方向不定，而昨 20:16 盘后抓取差额仅 −0.01 元——差异来自持仓行与
        # 账户头部两个区域的刷新时刻/精度不同步，不是账实不符。
        # 这里按「最敏感持仓的一个价格最小变动」推导可解释上限，
        # 仍然 fail-closed：超出该上限即判勾稽失败。
        price_quantum_cny = 0.0
        for row in positions:
            try:
                shares = float(row.get("shares") or 0)
            except (TypeError, ValueError):
                continue
            if shares > 0:
                price_quantum_cny = max(price_quantum_cny, shares * 0.001)
        effective_tolerance = max(
            reconciliation_tolerance_cny, price_quantum_cny * 1.5
        )
        if abs(calculated_difference) > effective_tolerance:
            errors.append("BROKER_RECONCILIATION_FAILED")

    # A valid all-cash account has no positions requiring a price.
    coverage = priced_count / len(positions) if positions else 1.0
    if coverage < 1:
        errors.append("VALUATION_COVERAGE_INCOMPLETE")
    if payload.get("status") == READY_STATUS and errors:
        errors.append("READY_STATUS_CONTRADICTS_VALIDATION")
    if payload.get("status") != READY_STATUS:
        warnings.append("UPSTREAM_STATUS_BLOCKED")

    return {
        "valid": not errors and payload.get("status") == READY_STATUS,
        "errors": list(dict.fromkeys(errors)),
        "warnings": warnings,
        "as_of": as_of.isoformat() if as_of else None,
        "as_of_age_days": as_of_age_days,
        "max_age_days": max_age_days,
        "stale": stale,
        "positions_count": len(positions),
        "priced_positions_count": priced_count,
        "valuation_coverage": round(coverage, 6),
        "calculated_positions_market_value_cny": round(position_sum, 2),
        "calculated_cash_cny": round(cash_sum, 2),
        "calculated_in_flight_cny": round(in_flight, 2),
        "calculated_total_asset_cny": round(calculated_total, 2),
    }


def evaluate_live_position_snapshot(
    payload: Mapping[str, Any],
    *,
    now: datetime | None = None,
    max_age_days: int = LIVE_SNAPSHOT_MAX_AGE_DAYS,
    require_complete_account_scope: bool = True,
    require_capture_time: bool = True,
    complete_scopes: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Fail-closed gate for a snapshot that claims to describe *today's* assets.

    ``validate_daily_position_update`` deliberately keeps ``stale`` out of
    ``valid`` so historical fixtures stay structural.  That means a caller can
    accept a 37-day-old payload as "valid".  Every live consumer (daily run,
    dashboard, health, review) must go through this gate instead, so that a
    stale, future-dated, unapproved or partially covered snapshot can never be
    promoted to ``VALIDATED_DAILY_UPDATE``.

    ``complete_scopes`` 是「按当前账户策略算作范围内完整」的 scope 标签集合
    （见 ``account_scope_policy.AccountScopePolicy.complete_scopes``）。默认
    ``None`` 保持遗留双账户语义（只认 ``ALL_APPROVED_ACCOUNTS``），因此任何
    放宽口径的调用都必须显式传入策略，不会静默发生。集合里的标签仍要求
    ``complete_account_coverage is True``，即“声明范围内完整”仍需证据。

    The returned mapping is the structural contract result plus the extra
    fail-closed errors; ``valid`` is False whenever any of them applies.
    """


    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("now must be timezone-aware")

    result = validate_daily_position_update(
        payload,
        today=current.astimezone(SHANGHAI).date(),
        max_age_days=max_age_days,
    )
    errors = list(result["errors"])

    if result["stale"]:
        errors.append("SNAPSHOT_STALE")
    age_days = result["as_of_age_days"]
    if age_days is not None and age_days < 0:
        errors.append("SNAPSHOT_AS_OF_IN_FUTURE")

    if require_capture_time:
        raw_capture = payload.get("generated_at")
        captured: datetime | None = None
        try:
            captured = datetime.fromisoformat(str(raw_capture).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            captured = None
        if captured is None or captured.tzinfo is None:
            errors.append("SNAPSHOT_CAPTURE_TIME_INVALID")
        elif captured.astimezone(timezone.utc) > current.astimezone(timezone.utc) + CAPTURE_CLOCK_SKEW:
            errors.append("SNAPSHOT_CAPTURE_TIME_IN_FUTURE")

    scope = payload.get("account_scope")
    coverage = payload.get("complete_account_coverage")
    accepted_scopes = (
        frozenset({COMPLETE_ACCOUNT_SCOPE})
        if complete_scopes is None
        else frozenset(str(item) for item in complete_scopes)
    )
    if require_complete_account_scope:
        if scope is not None and scope not in accepted_scopes:
            errors.append("ACCOUNT_SCOPE_INCOMPLETE")
        if scope not in accepted_scopes or coverage is not True:
            # 缺少来源声明与声明为单账户同等对待：没有证据就不代表该范围完整。
            errors.append("ACCOUNT_SCOPE_UNVERIFIED")

    return {
        **result,
        "valid": not errors and bool(result["valid"]),
        "errors": list(dict.fromkeys(errors)),
        "account_scope": scope,
        "complete_account_coverage": coverage is True,
        "complete_scopes": sorted(accepted_scopes),
        "evaluated_at": current.astimezone(timezone.utc).isoformat(),
        "max_age_days": max_age_days,
    }
