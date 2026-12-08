from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb

from foundf_db.backup import run_restore_drill
from foundf_db.event_store import InvestmentEventStore
from foundf_db.health import inspect_data_assets
from foundf_db.warehouse import Warehouse
from tests.backup_helpers import create_test_backup


def test_missing_database_fails_closed(tmp_path):
    result = inspect_data_assets(data_root=tmp_path)
    assert result["status"] == "CRITICAL"
    assert result["decision_data_ready"] is False
    assert "DATABASE_MISSING" in result["blockers"]


def test_health_projects_matching_restore_drill_evidence(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    created = create_test_backup(data_root=tmp_path)
    drill = run_restore_drill(created["backup_path"], data_root=tmp_path)
    result = inspect_data_assets(data_root=tmp_path, now=date.fromisoformat(drill["completed_at"][:10]))
    assert result["backup"]["restore_drill"]["status"] == "PASSED"
    assert result["backup"]["restore_drill"]["backup_id"] == Path(created["backup_path"]).name
    assert result["backup"]["verification"]["status"] == "VALID"


def test_health_rejects_latest_backup_when_content_is_tampered(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    created = create_test_backup(data_root=tmp_path)
    database = Path(created["backup_path"]) / "finance.duckdb"
    database.write_bytes(database.read_bytes() + b"tampered")
    result = inspect_data_assets(data_root=tmp_path)
    assert result["backup"]["manifest_ready"] is False
    assert result["backup"]["verification"]["status"] == "INVALID"
    assert "VERIFIED_BACKUP_NOT_FOUND" in result["warnings"]


def test_health_remains_readable_while_same_process_has_writer_connection(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    connection = duckdb.connect(str(tmp_path / "finance.duckdb"))
    try:
        result = inspect_data_assets(data_root=tmp_path)
    finally:
        connection.close()
    assert result["database_ready"] is True
    assert "DATABASE_READ_FAILED" not in result["blockers"]


def test_stale_or_empty_decision_data_is_explicit(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    warehouse = Warehouse(tmp_path / "finance.duckdb")
    warehouse.init()
    warehouse.insert("daily_price", [{"date": "2026-01-01", "symbol": "TEST", "close": 10, "source": "golden"}])
    warehouse.close()
    result = inspect_data_assets(data_root=tmp_path, now=date(2026, 7, 23))
    assert result["status"] == "BLOCKED_DATA"
    assert "MARKET_DATA_STALE" in result["blockers"]
    assert "PORTFOLIO_EMPTY" in result["blockers"]
    assert "EVENT_HISTORY_EMPTY" in result["warnings"]


def test_missing_event_archive_blocks_integrity(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    warehouse = Warehouse(tmp_path / "finance.duckdb")
    warehouse.init()
    warehouse.insert("investment_event", [{
        "event_id": "evt_missing", "occurred_at": "2026-07-23", "discovered_at": "2026-07-23",
        "event_type": "COMPANY", "title": "missing archive", "summary": "test",
        "materiality_score": 80, "risk_score": 50, "confidence_score": 50,
        "verification_status": "REVIEW_REQUIRED", "archive_relpath": "event_archive/missing.json",
        "content_hash": "missing-hash",
    }])
    warehouse.close()
    result = inspect_data_assets(data_root=tmp_path)
    assert "EVENT_ARCHIVE_MISSING" in result["blockers"]


def test_missing_broker_simulation_archive_blocks_integrity(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    warehouse = Warehouse(tmp_path / "finance.duckdb")
    warehouse.execute(
        "INSERT INTO broker_sim_export_archive "
        "(artifact_id, export_kind, broker, client_name, exported_at, received_at, "
        "source_filename, source_sha256, source_size_bytes, account_mode, "
        "account_proof_reference, confirmation_reference, archive_relpath) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ["bsx_missing", "FILL", "GUOSEN", "GOLDSUN_PC", "2026-07-30T09:00:00+00:00",
         "2026-07-30T09:01:00+00:00", "fills.csv", "a" * 64, 10, "SIMULATION",
         "proof-1", "confirm-1", "raw/broker_simulation_exports/missing"],
    )
    warehouse.close()
    result = inspect_data_assets(data_root=tmp_path)
    assert "BROKER_SIM_ARCHIVE_MISSING" in result["blockers"]
    assert result["archive_integrity"]["missing_broker_sim_archives"] == 1


def test_orphan_price_symbols_fail_security_master_coverage(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    warehouse = Warehouse(tmp_path / "finance.duckdb")
    warehouse.init()
    warehouse.insert("stock_basic", [{"code": "KNOWN", "name": "Known", "market": "A", "currency": "CNY"}])
    warehouse.insert("daily_price", [
        {"date": "2026-07-30", "symbol": "KNOWN", "close": 10, "source": "golden"},
        {"date": "2026-07-30", "symbol": "ORPHAN", "close": 20, "source": "golden"},
    ])
    warehouse.close()
    result = inspect_data_assets(data_root=tmp_path, now=date(2026, 7, 30))
    assert "SECURITY_MASTER_PRICE_COVERAGE_LOW" in result["blockers"]
    assert result["coverage"]["daily_price_symbols"] == 2
    assert result["coverage"]["daily_price_symbols_with_security_master"] == 1
    assert result["coverage"]["security_master_price_coverage"] == 0.5


def test_one_fresh_symbol_does_not_hide_stale_market_coverage(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    warehouse = Warehouse(tmp_path / "finance.duckdb")
    warehouse.init()
    warehouse.insert("stock_basic", [
        {"code": "FRESH", "name": "Fresh", "market": "A", "currency": "CNY"},
        {"code": "STALE", "name": "Stale", "market": "A", "currency": "CNY"},
    ])
    warehouse.insert("daily_price", [
        {"date": "2026-07-30", "symbol": "FRESH", "close": 10, "source": "golden"},
        {"date": "2026-05-29", "symbol": "STALE", "close": 20, "source": "golden"},
    ])
    warehouse.insert("portfolio", [{
        "symbol": "FRESH", "name": "Fresh", "market": "A", "asset_type": "STOCK",
        "shares": 1, "currency": "CNY",
    }])
    warehouse.close()
    result = inspect_data_assets(data_root=tmp_path, now=date(2026, 7, 30))
    assert result["latest_market_date"] == "2026-07-30"
    assert "MARKET_DATA_STALE" not in result["blockers"]
    assert "MARKET_PRICE_COVERAGE_LOW" in result["blockers"]
    assert result["coverage"]["daily_price_fresh_coverage"] == 0.5
    assert result["decision_data_ready"] is False


def test_portfolio_requires_master_and_fresh_price_coverage(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    warehouse = Warehouse(tmp_path / "finance.duckdb")
    warehouse.init()
    warehouse.insert("stock_basic", [
        {"code": "FRESH", "name": "Fresh", "market": "A", "currency": "CNY"},
        {"code": "STALE", "name": "Stale", "market": "A", "currency": "CNY"},
    ])
    warehouse.insert("daily_price", [
        {"date": "2026-07-30", "symbol": "FRESH", "close": 10, "source": "golden"},
        {"date": "2026-07-01", "symbol": "STALE", "close": 20, "source": "golden"},
    ])
    warehouse.insert("portfolio", [
        {"symbol": "FRESH", "name": "Fresh", "market": "A", "asset_type": "STOCK", "shares": 1, "currency": "CNY"},
        {"symbol": "STALE", "name": "Stale", "market": "A", "asset_type": "STOCK", "shares": 1, "currency": "CNY"},
        {"symbol": "UNKNOWN", "name": "Unknown", "market": "A", "asset_type": "STOCK", "shares": 1, "currency": "CNY"},
    ])
    warehouse.close()
    result = inspect_data_assets(data_root=tmp_path, now=date(2026, 7, 30))
    assert "PORTFOLIO_SECURITY_MASTER_COVERAGE_LOW" in result["blockers"]
    assert "PORTFOLIO_PRICE_COVERAGE_LOW" in result["blockers"]
    assert result["coverage"]["portfolio_security_master_coverage"] == 0.666667
    assert result["coverage"]["portfolio_fresh_price_coverage"] == 0.333333


def test_cn_quote_snapshot_satisfies_realtime_quote_presence(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    warehouse = Warehouse(tmp_path / "finance.duckdb")
    warehouse.init()
    warehouse.insert("cn_quote_snapshot", [{
        "ts": "2026-07-30T02:00:00+00:00", "symbol": "600000", "last": 10.0,
        "source": "eastmoney", "fetched_at": "2026-07-30T02:00:01+00:00",
    }])
    warehouse.close()
    result = inspect_data_assets(data_root=tmp_path, now=date(2026, 7, 30))
    assert result["table_counts"]["cn_quote_snapshot"] == 1
    assert "MARKET_WATCH_SNAPSHOT_EMPTY" not in result["warnings"]


def test_manual_backup_directory_does_not_mask_latest_manifest(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    created = create_test_backup(data_root=tmp_path)
    manual = tmp_path / "backups" / "manual_pre_datasource_20990101"
    manual.mkdir()
    (manual / "notes.txt").write_text("manual snapshot", encoding="utf-8")
    result = inspect_data_assets(data_root=tmp_path)
    assert result["backup"]["latest_path"] == created["backup_path"]
    assert result["backup"]["verification"]["status"] == "VALID"
    assert "VERIFIED_BACKUP_NOT_FOUND" not in result["warnings"]
