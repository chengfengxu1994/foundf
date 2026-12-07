from __future__ import annotations

import json
from pathlib import Path

import duckdb

from foundf_db.backup import create_backup


def seed_business_inputs(data: Path) -> Path:
    data.mkdir(parents=True, exist_ok=True)
    (data / "consolidated_position_update.json").write_text(
        json.dumps(
            {
                "schema_version": "foundf.daily_position.v1",
                "status": "READY",
                "as_of": "2026-10-20",
                "account_scope": "ALL_APPROVED_ACCOUNTS",
                "complete_account_coverage": True,
                "positions": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    broker = data / "broker_real_inputs"
    broker.mkdir(exist_ok=True)
    con = duckdb.connect(str(broker / "real_account.duckdb"))
    try:
        con.execute("CREATE TABLE synthetic_backup_probe (id INTEGER)")
    finally:
        con.close()
    reports = data / "reports"
    reports.mkdir(exist_ok=True)
    (reports / "daily.md").write_text("# trusted report\n", encoding="utf-8")
    return reports


def create_test_backup(**kwargs):
    seed_business_inputs(Path(kwargs["data_root"]))
    return create_backup(**kwargs)
