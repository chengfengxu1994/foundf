from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from foundf_db import Warehouse
from foundf_db.walk_forward_input_store import (
    WalkForwardInputError,
    WalkForwardInputStore,
    canonical_price_hash,
)


def _artifact(path: Path) -> dict:
    payload = path.read_bytes()
    return {
        "path": path.name,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "size_bytes": len(payload),
    }


def _fixture(tmp_path: Path, *, overlap: bool = False):
    data_root = tmp_path / "data"
    db_path = data_root / "finance.duckdb"
    warehouse = Warehouse(db_path)
    warehouse.init()
    rows_by_symbol = {}
    for index, symbol in enumerate(("AAA", "BBB", "BMK")):
        rows = [
            {
                "date": day,
                "symbol": symbol,
                "open": 10.0 + index + offset,
                "close": 10.5 + index + offset,
                "adj_factor": None,
                "source": "vendor_total_return",
            }
            for offset, day in enumerate(
                ("2024-01-01", "2024-01-02", "2024-01-03")
            )
        ]
        warehouse.insert("daily_price", rows)
        rows_by_symbol[symbol] = rows
    warehouse.close()

    source = tmp_path / "source"
    source.mkdir()
    membership_file = source / "constituents.csv"
    price_file = source / "vendor-evidence.txt"
    membership_file.write_text("symbol,from,to\nAAA,2024-01-01,\n", encoding="utf-8")
    price_file.write_text("vendor total-return methodology v1\n", encoding="utf-8")
    common = {
        "basis": "TOTAL_RETURN_ADJUSTED",
        "price_field": "close",
        "adjustment_method": "VENDOR_TOTAL_RETURN_SERIES",
        "source_id": "vendor-dataset-v1",
        "warehouse_source": "vendor_total_return",
        "data_start": "2024-01-01",
        "data_end": "2024-01-03",
        "first_session": "2024-01-01",
        "last_session": "2024-01-03",
        "expected_row_count": 3,
        "artifact": _artifact(price_file),
    }
    memberships = [
        {
            "symbol": symbol,
            "effective_from": "2024-01-01",
            "effective_to": None,
            "source_id": "vendor-dataset-v1",
        }
        for symbol in ("AAA", "BBB")
    ]
    if overlap:
        memberships.append(
            {
                "symbol": "AAA",
                "effective_from": "2024-01-02",
                "effective_to": None,
                "source_id": "vendor-dataset-v1",
            }
        )
    manifest = {
        "schema_version": "foundf.walk_forward_inputs.v1",
        "dataset_id": "golden-input-v1",
        "universe_id": "golden-universe",
        "generated_at": "2024-01-04T00:00:00+00:00",
        "as_of": "2024-01-04",
        "research_start": "2024-01-01",
        "research_end": "2024-01-03",
        "sources": [
            {
                "source_id": "vendor-dataset-v1",
                "provider": "golden-vendor",
                "dataset_version": "2024-01-04",
                "retrieved_at": "2024-01-04T00:00:00+00:00",
                "license_reference": "test-license",
                "storage_permitted": True,
            }
        ],
        "membership_artifact": _artifact(membership_file),
        "memberships": memberships,
        "price_series": [
            {"symbol": symbol, **common, "warehouse_sha256": canonical_price_hash(rows)}
            for symbol, rows in rows_by_symbol.items()
            if symbol != "BMK"
        ],
        "benchmark": {
            "symbol": "BMK",
            "benchmark_id": "golden-benchmark",
            **common,
            "warehouse_sha256": canonical_price_hash(rows_by_symbol["BMK"]),
        },
    }
    manifest_path = source / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return WalkForwardInputStore(data_root=data_root, db_path=db_path), manifest_path


def test_archive_is_immutable_and_requires_separate_basis_approval(tmp_path):
    store, manifest_path = _fixture(tmp_path)

    archived = store.archive_bundle(manifest_path)
    readiness = store.readiness(minimum_universe_size=2)

    assert archived["status"] == "ARCHIVED_HASH_VERIFIED_RAW_ONLY"
    assert readiness["status"] == "NOT_READY"
    assert readiness["series_verified"] == 3
    assert readiness["minimum_active_universe"] == 2
    assert readiness["basis_approved"] is False
    assert readiness["blockers"] == ["TOTAL_RETURN_BASIS_APPROVAL_MISSING"]
    assert readiness["production_change_allowed"] is False
    assert readiness["automatic_trade_allowed"] is False

    approval = store.approve_total_return_basis(
        archived["bundle_id"],
        reviewer="test-reviewer",
        confirmation_reference="TEST-REVIEW-001",
    )
    ready = store.readiness(minimum_universe_size=2)

    assert approval["status"] == "BASIS_APPROVED_FOR_RESEARCH_ONLY"
    assert ready["status"] == "READY_FOR_RESEARCH"
    assert ready["blockers"] == []
    assert ready["series_verified"] == ready["series_expected"] == 3
    assert ready["production_change_allowed"] is False
    assert ready["automatic_trade_allowed"] is False


def test_archive_is_idempotent_but_tampering_fails_verification(tmp_path):
    store, manifest_path = _fixture(tmp_path)
    archived = store.archive_bundle(manifest_path)

    assert store.archive_bundle(manifest_path)["status"] == "EXISTS"
    artifact = (
        store.data_root
        / "raw"
        / "walk_forward_inputs"
        / archived["bundle_id"]
        / "vendor-evidence.txt"
    )
    artifact.chmod(0o640)
    artifact.write_text("tampered\n", encoding="utf-8")

    with pytest.raises(WalkForwardInputError) as caught:
        store.verify_bundle(archived["bundle_id"])
    assert caught.value.code in {"ARTIFACT_SIZE_MISMATCH", "ARTIFACT_HASH_MISMATCH"}
    assert store.readiness(minimum_universe_size=2)["status"] == "NOT_READY"
    assert "WALK_FORWARD_INPUT_ARCHIVE_INVALID" in store.readiness(
        minimum_universe_size=2
    )["blockers"]


def test_warehouse_content_change_is_detected_even_when_dates_and_count_match(tmp_path):
    store, manifest_path = _fixture(tmp_path)
    archived = store.archive_bundle(manifest_path)
    store.approve_total_return_basis(
        archived["bundle_id"],
        reviewer="test-reviewer",
        confirmation_reference="TEST-REVIEW-002",
    )
    with Warehouse(store.db_path) as warehouse:
        warehouse.execute(
            "UPDATE daily_price SET close = close + 1 WHERE symbol = 'AAA' "
            "AND date = '2024-01-02'"
        )

    readiness = store.readiness(minimum_universe_size=2)

    assert readiness["status"] == "NOT_READY"
    assert "WAREHOUSE_CONTENT_HASH_MISMATCH:AAA" in readiness["blockers"]
    assert readiness["series_verified"] == 2


def test_manifest_rejects_overlapping_membership_and_unproven_basis(tmp_path):
    store, overlap_path = _fixture(tmp_path / "overlap", overlap=True)
    with pytest.raises(WalkForwardInputError) as caught:
        store.archive_bundle(overlap_path)
    assert caught.value.code == "MEMBERSHIP_INTERVAL_OVERLAP"

    store, manifest_path = _fixture(tmp_path / "basis")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw["price_series"][0]["basis"] = "RAW_UNADJUSTED"
    manifest_path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(WalkForwardInputError) as caught:
        store.archive_bundle(manifest_path)
    assert caught.value.code == "TOTAL_RETURN_ADJUSTMENT_NOT_PROVEN"


def test_source_tree_rejects_unlisted_files_and_symlinks(tmp_path):
    store, manifest_path = _fixture(tmp_path / "extra")
    (manifest_path.parent / "secret.txt").write_text("not declared", encoding="utf-8")
    with pytest.raises(WalkForwardInputError) as caught:
        store.archive_bundle(manifest_path)
    assert caught.value.code == "ARTIFACT_SET_MISMATCH"

    store, manifest_path = _fixture(tmp_path / "link")
    try:
        (manifest_path.parent / "link.txt").symlink_to(
            manifest_path.parent / "vendor-evidence.txt"
        )
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation is unavailable on this platform: {exc}")
    with pytest.raises(WalkForwardInputError) as caught:
        store.archive_bundle(manifest_path)
    assert caught.value.code == "ARTIFACT_SYMLINK_FORBIDDEN"


# ---------- 真 PIT 宇宙重建 Phase 3：manifest v2 合同 ----------

from foundf_db.walk_forward_input_store import (  # noqa: E402
    SCHEMA_VERSION_V2,
    validate_manifest,
)


def _v2_fixture(tmp_path: Path, *, bbb_data_end: str = "2024-01-02",
                benchmark_data_end: str = "2024-01-03"):
    """v2 fixture：BBB 为退市标的（effective_to=2024-01-02 < research_end）。

    research 区间 2024-01-01~2024-01-03；AAA/BMK 全覆盖，BBB 只覆盖到自身
    membership 讫日。bbb_data_end / benchmark_data_end 可缩短实际行情行
    （数据与声明一致地截尾），用于覆盖不足场景。返回 (store, manifest_path,
    raw_manifest_dict)。
    """
    data_root = tmp_path / "data"
    db_path = data_root / "finance.duckdb"
    warehouse = Warehouse(db_path)
    warehouse.init()
    all_days = ("2024-01-01", "2024-01-02", "2024-01-03")
    days_by_symbol = {
        "AAA": all_days,
        "BBB": tuple(day for day in all_days if day <= bbb_data_end),
        "BMK": tuple(day for day in all_days if day <= benchmark_data_end),
    }
    rows_by_symbol = {}
    for index, (symbol, days) in enumerate(days_by_symbol.items()):
        rows = [
            {
                "date": day,
                "symbol": symbol,
                "open": 10.0 + index + offset,
                "close": 10.5 + index + offset,
                "adj_factor": None,
                "source": "vendor_total_return",
            }
            for offset, day in enumerate(days)
        ]
        warehouse.insert("daily_price", rows)
        rows_by_symbol[symbol] = rows
    warehouse.close()

    source = tmp_path / "source"
    source.mkdir()
    membership_file = source / "membership.json"
    price_file = source / "vendor-evidence.txt"
    membership_file.write_text("pit membership\n", encoding="utf-8")
    price_file.write_text("vendor total-return methodology v1\n", encoding="utf-8")

    def price_entry(symbol: str, data_end_override: str | None = None) -> dict:
        rows = rows_by_symbol[symbol]
        data_end = data_end_override or rows[-1]["date"]
        return {
            "symbol": symbol,
            "basis": "TOTAL_RETURN_ADJUSTED",
            "price_field": "close",
            "adjustment_method": "VENDOR_TOTAL_RETURN_SERIES",
            "source_id": "vendor-dataset-v1",
            "warehouse_source": "vendor_total_return",
            "data_start": rows[0]["date"],
            "data_end": data_end,
            "first_session": rows[0]["date"],
            "last_session": rows[-1]["date"],
            "expected_row_count": len(rows),
            "warehouse_sha256": canonical_price_hash(rows),
            "artifact": _artifact(price_file),
        }

    memberships = [
        {
            "symbol": "AAA",
            "effective_from": "2024-01-01",
            "effective_to": None,
            "source_id": "vendor-dataset-v1",
        },
        {
            "symbol": "BBB",
            "effective_from": "2024-01-01",
            "effective_to": "2024-01-02",
            "source_id": "vendor-dataset-v1",
        },
    ]
    manifest = {
        "schema_version": SCHEMA_VERSION_V2,
        "dataset_id": "golden-input-v2",
        "universe_id": "golden-universe-pit",
        "generated_at": "2024-01-04T00:00:00+00:00",
        "as_of": "2024-01-04",
        "research_start": "2024-01-01",
        "research_end": "2024-01-03",
        "sources": [
            {
                "source_id": "vendor-dataset-v1",
                "provider": "golden-vendor",
                "dataset_version": "2024-01-04",
                "retrieved_at": "2024-01-04T00:00:00+00:00",
                "license_reference": "test-license",
                "storage_permitted": True,
            }
        ],
        "membership_artifact": _artifact(membership_file),
        "memberships": memberships,
        "price_series": [
            price_entry("AAA"),
            price_entry("BBB", bbb_data_end),
        ],
        "benchmark": {
            "symbol": "BMK",
            "benchmark_id": "golden-benchmark",
            **price_entry("BMK", benchmark_data_end),
        },
    }
    manifest_path = source / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return (
        WalkForwardInputStore(data_root=data_root, db_path=db_path),
        manifest_path,
        manifest,
    )


def test_v2_manifest_accepts_delisted_member_interval_coverage(tmp_path):
    """v2：退市标的只覆盖自身 membership 区间即可归档；v1 同一数据必拒。"""
    store, manifest_path, manifest = _v2_fixture(tmp_path)

    archived = store.archive_bundle(manifest_path)

    assert archived["status"] == "ARCHIVED_HASH_VERIFIED_RAW_ONLY"
    assert archived["schema_version"] == SCHEMA_VERSION_V2
    assert archived["production_change_allowed"] is False
    assert archived["automatic_trade_allowed"] is False
    readiness = store.readiness(minimum_universe_size=1)
    assert readiness["series_verified"] == 3
    assert readiness["blockers"] == ["TOTAL_RETURN_BASIS_APPROVAL_MISSING"]

    # 同一 manifest 改成 v1 schema → 全覆盖要求拒绝退市标的
    v1_manifest = {**manifest, "schema_version": "foundf.walk_forward_inputs.v1"}
    with pytest.raises(WalkForwardInputError) as caught:
        validate_manifest(v1_manifest)
    assert caught.value.code == "PRICE_DECLARED_COVERAGE_INSUFFICIENT"


def test_v2_rejects_data_ending_before_membership_end(tmp_path):
    """v2：行情在 membership 讫日前就结束（覆盖不足）仍 fail-closed。"""
    store, manifest_path, _ = _v2_fixture(tmp_path, bbb_data_end="2024-01-01")
    with pytest.raises(WalkForwardInputError) as caught:
        store.archive_bundle(manifest_path)
    assert caught.value.code == "PRICE_DECLARED_COVERAGE_INSUFFICIENT"


def test_v2_benchmark_still_requires_full_research_coverage(tmp_path):
    """v2：基准序列不享受区间放宽，仍须覆盖全 research 区间。"""
    store, manifest_path, _ = _v2_fixture(tmp_path, benchmark_data_end="2024-01-02")
    with pytest.raises(WalkForwardInputError) as caught:
        store.archive_bundle(manifest_path)
    assert caught.value.code == "PRICE_DECLARED_COVERAGE_INSUFFICIENT"
