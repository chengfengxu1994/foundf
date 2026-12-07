"""Deterministic, synthetic weekday prices for the public research demo."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable

import numpy as np

DATASET_ID = "foundf-synthetic-weekday-v1"
SEED = 20260901
START = date(2022, 1, 3)
END = date(2024, 12, 31)
ASSETS = tuple(f"SYNTH_{index:02d}" for index in range(1, 9))
BENCHMARK = "SYNTH_BENCH"


def sessions(start: date = START, end: date = END) -> tuple[date, ...]:
    """Return synthetic weekday sessions, not an exchange trading calendar."""
    days = []
    current = start
    while current <= end:
        if current.weekday() < 5:
            days.append(current)
        current += timedelta(days=1)
    return tuple(days)


def _price_rows() -> list[dict[str, object]]:
    rng = np.random.default_rng(SEED)
    days = sessions()
    shared = rng.normal(0.00015, 0.006, len(days))
    rows: list[dict[str, object]] = []
    for index, symbol in enumerate((*ASSETS, BENCHMARK)):
        idiosyncratic = rng.normal(0, 0.007 if symbol != BENCHMARK else 0.002, len(days))
        drift = 0.00010 + index * 0.000025 if symbol != BENCHMARK else 0.00016
        returns = np.clip(drift + shared + idiosyncratic, -0.08, 0.08)
        closes = 100.0 * np.cumprod(1.0 + returns)
        overnight = rng.normal(0, 0.0015, len(days))
        opens = np.r_[100.0, closes[:-1]] * (1.0 + overnight)
        for day, open_price, close in zip(days, opens, closes):
            spread = abs(float(close - open_price)) * 0.5 + float(close) * 0.003
            rows.append(
                {
                    "date": day.isoformat(),
                    "symbol": symbol,
                    "open": round(float(open_price), 6),
                    "high": round(max(float(open_price), float(close)) + spread, 6),
                    "low": round(max(0.01, min(float(open_price), float(close)) - spread), 6),
                    "close": round(float(close), 6),
                    "volume": float(100_000 + index * 10_000),
                    "amount": float((100_000 + index * 10_000) * close),
                    "adj_factor": 1.0,
                    "source": DATASET_ID,
                    "quality_score": 100,
                }
            )
    return rows


def load_synthetic_warehouse(warehouse: object) -> dict[str, object]:
    """Create and replace only namespaced synthetic rows in a demo warehouse."""
    from foundf_db import Warehouse

    if not isinstance(warehouse, Warehouse):
        raise TypeError("warehouse must be a foundf_db.Warehouse")
    warehouse.init()
    warehouse.execute(
        "CREATE TABLE IF NOT EXISTS demo_metadata "
        "(key VARCHAR PRIMARY KEY, value VARCHAR NOT NULL)"
    )
    stocks = [
        {
            "code": symbol,
            "name": symbol,
            "market": "SYNTHETIC",
            "asset_type": "BENCHMARK" if symbol == BENCHMARK else "STOCK",
            "industry": "SYNTHETIC",
            "list_date": START.isoformat(),
            "status": "active",
            "currency": "SYNTHETIC",
        }
        for symbol in (*ASSETS, BENCHMARK)
    ]
    rows = _price_rows()
    warehouse.insert("stock_basic", stocks, conflict_strategy="replace")
    warehouse.insert("daily_price", rows, conflict_strategy="replace")
    metadata: Iterable[tuple[str, object]] = (
        ("dataset_id", DATASET_ID),
        ("synthetic", "true"),
        ("seed", SEED),
        ("calendar", "WEEKDAYS_NOT_EXCHANGE_CALENDAR"),
        ("price_basis", "SYNTHETIC_TOTAL_RETURN_ADJUSTED"),
    )
    warehouse.conn.executemany(
        "INSERT OR REPLACE INTO demo_metadata (key, value) VALUES (?, ?)",
        [(key, str(value)) for key, value in metadata],
    )
    return {
        "dataset_id": DATASET_ID,
        "seed": SEED,
        "assets": list(ASSETS),
        "benchmark": BENCHMARK,
        "sessions": len(sessions()),
        "price_rows": len(rows),
        "start": START.isoformat(),
        "end": END.isoformat(),
    }
