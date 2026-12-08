import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.integration

from foundf_demo import healthcheck, run_demo


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    root = tmp_path_factory.mktemp("foundf-demo")
    return root, run_demo(root)


def test_real_demo_runs_factor_and_walk_forward_engines(demo):
    root, result = demo
    assert (root / "demo.duckdb").is_file()
    assert not (root / "finance.duckdb").exists()
    assert result["dataset"]["rows"] == 7038
    assert result["dataset"]["synthetic"] is True
    assert result["factors"]["selected"]
    assert len(result["walk_forward"]["windows"]) == 7
    assert result["automatic_trade_allowed"] is False
    for window in result["walk_forward"]["windows"]:
        assert window["train_end"] < window["test_start"]
        assert window["net_return"] == pytest.approx(window["gross_return"] - window["cost_return"])


def test_demo_data_is_deterministic_and_health_is_read_only(demo):
    root, first = demo
    paths = [root / "demo.duckdb", root / "latest.json", root / "walk_forward_evidence.json"]
    before = {path: path.stat().st_mtime_ns for path in paths}
    health = healthcheck(root)
    assert health["status"] == "ok"
    assert all(path.stat().st_mtime_ns == before[path] for path in paths)
    second = run_demo(root)
    assert second["dataset"]["sha256"] == first["dataset"]["sha256"]
    assert second["factors"] == first["factors"]
    assert second["walk_forward"]["summary"] == first["walk_forward"]["summary"]


def test_health_fails_closed_without_creating_artifacts(tmp_path):
    root = tmp_path / "missing"
    result = healthcheck(root)
    assert result["status"] == "error"
    assert "DEMO_RESULT_INVALID" in result["errors"]
    assert not root.exists()


def test_health_rejects_malformed_result_shape(tmp_path):
    root = tmp_path / "malformed"
    root.mkdir()
    (root / "latest.json").write_text(json.dumps({"dataset": []}), encoding="utf-8")
    result = healthcheck(root)
    assert result["status"] == "error"
    assert "DEMO_RESULT_INVALID" in result["errors"]


def _run_cli(arguments, *, timeout):
    try:
        return subprocess.run(
            arguments, check=False, capture_output=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise AssertionError(
            f"CLI timed out after {timeout}s: {arguments}\n"
            f"stdout={exc.stdout}\nstderr={exc.stderr}"
        ) from exc


def test_documented_cli_smoke(tmp_path):
    root = tmp_path / "cli-demo"
    run = _run_cli(
        [sys.executable, "-m", "foundf_demo", "run", "--root", str(root)],
        timeout=180,
    )
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)["schema_version"] == "foundf.demo.v1"
    health = _run_cli(
        [sys.executable, "-m", "foundf_demo", "health", "--root", str(root)],
        timeout=60,
    )
    assert health.returncode == 0, health.stderr
    assert json.loads(health.stdout)["status"] == "ok"
