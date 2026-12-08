from __future__ import annotations

import json

import duckdb
import pytest

from foundf_demo import healthcheck, run_demo


@pytest.fixture()
def demo_root(tmp_path):
    root = tmp_path / "demo"
    run_demo(root)
    return root


def test_health_detects_evidence_tampering(demo_root):
    path = demo_root / "walk_forward_evidence.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["summary"]["avg_sharpe"] += 1.0
    path.write_text(json.dumps(payload), encoding="utf-8")
    result = healthcheck(demo_root)
    assert result["status"] == "error"
    assert "DEMO_EVIDENCE_HASH_MISMATCH" in result["errors"]
    assert result["checks"]["evidence_hash_valid"] is False


def test_health_detects_database_tampering(demo_root):
    connection = duckdb.connect(str(demo_root / "demo.duckdb"))
    try:
        connection.execute("UPDATE daily_price SET close = close + 1 WHERE symbol = 'SYNTH_01'")
    finally:
        connection.close()
    result = healthcheck(demo_root)
    assert result["status"] == "error"
    assert "DEMO_DATASET_HASH_MISMATCH" in result["errors"]
    assert result["checks"]["dataset_hash_valid"] is False
