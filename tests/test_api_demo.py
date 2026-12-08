import json

import pytest

pytestmark = pytest.mark.integration

from fastapi.testclient import TestClient

from api.main import app
from foundf import __version__
from foundf_demo import run_demo


def test_demo_api_is_not_initialized_by_a_read_request(tmp_path, monkeypatch):
    monkeypatch.setenv("FOUNDF_DATA_ROOT", str(tmp_path))
    with TestClient(app) as client:
        response = client.get("/api/demo")
    assert response.status_code == 404
    assert response.json()["status"] == "DEMO_NOT_INITIALIZED"
    assert not (tmp_path / "demo").exists()


def test_demo_api_and_dashboard_use_real_generated_result(tmp_path, monkeypatch):
    monkeypatch.setenv("FOUNDF_DATA_ROOT", str(tmp_path))
    generated = run_demo(tmp_path / "demo")
    with TestClient(app) as client:
        status = client.get("/api/status")
        response = client.get("/api/demo")
        page = client.get("/demo")
    assert status.status_code == 200
    assert status.json()["version"] == __version__
    assert response.status_code == 200
    assert response.json()["dataset"]["sha256"] == generated["dataset"]["sha256"]
    assert response.json()["automatic_trade_allowed"] is False
    assert page.status_code == 200
    assert "Synthetic research demo" in page.text


def test_demo_api_rejects_wrong_field_shapes(tmp_path, monkeypatch):
    root = tmp_path / "demo"
    root.mkdir(parents=True)
    (root / "latest.json").write_text(json.dumps({
        "schema_version": "foundf.demo.v1", "dataset": [],
        "research_only": True, "automatic_trade_allowed": False,
        "production_change_allowed": False,
    }), encoding="utf-8")
    monkeypatch.setenv("FOUNDF_DATA_ROOT", str(tmp_path))
    with TestClient(app) as client:
        response = client.get("/api/demo")
    assert response.status_code == 409
    assert response.json()["status"] == "DEMO_RESULT_INVALID"


def test_demo_api_rejects_non_synthetic_or_unsafe_payload(tmp_path, monkeypatch):
    root = tmp_path / "demo"
    root.mkdir(parents=True)
    (root / "latest.json").write_text(json.dumps({
        "schema_version": "foundf.demo.v1", "dataset": {"synthetic": True},
        "research_only": True, "automatic_trade_allowed": True,
        "production_change_allowed": False,
    }), encoding="utf-8")
    monkeypatch.setenv("FOUNDF_DATA_ROOT", str(tmp_path))
    with TestClient(app) as client:
        response = client.get("/api/demo")
    assert response.status_code == 409
    assert response.json()["status"] == "DEMO_RESULT_INVALID"
