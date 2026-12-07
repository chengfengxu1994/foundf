from __future__ import annotations

import json
import sys
import types
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import duckdb

import foundf_db.runtime_scheduler as runtime
from foundf_db.event_store import InvestmentEventStore


def _seed_restorable_inputs(data_root):
    (data_root / "consolidated_position_update.json").write_text(
        json.dumps({
            "schema_version": "foundf.daily_position.v1",
            "status": "READY",
            "as_of": "2026-10-20",
            "account_scope": "ALL_APPROVED_ACCOUNTS",
            "complete_account_coverage": True,
            "positions": [],
        }),
        encoding="utf-8",
    )
    broker = data_root / "broker_real_inputs"
    broker.mkdir(exist_ok=True)
    connection = duckdb.connect(str(broker / "real_account.duckdb"))
    try:
        connection.execute("CREATE TABLE synthetic_backup_probe (id INTEGER)")
    finally:
        connection.close()
    reports = data_root / "reports"
    reports.mkdir(exist_ok=True)
    (reports / "daily.md").write_text("# report\n", encoding="utf-8")


def test_parse_time_and_next_run():
    assert runtime._parse_time("18:15") == (18, 15)
    now = datetime.fromisoformat("2026-07-30T18:16:00+08:00")
    assert runtime._next_run(now, 18, 15).isoformat() == "2026-07-31T18:15:00+08:00"


def test_run_once_writes_credential_free_state(monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "execute_task", lambda task, data_root: {
        "status": "COMPLETED", "providers": ["baostock"],
    })
    state = runtime.run_once("collect", data_root=tmp_path)
    assert state["status"] == "COMPLETED"
    saved = json.loads((tmp_path / "runtime" / "collect.json").read_text())
    assert saved["schema_version"] == "foundf.runtime_scheduler.v1"
    assert saved["result"]["providers"] == ["baostock"]
    assert runtime.health("collect", data_root=tmp_path)["status"] == "HEALTHY"


def test_run_once_failure_records_only_error_type(monkeypatch, tmp_path):
    def fail(_task, *, data_root):
        raise RuntimeError("credential-like-message-must-not-be-persisted")

    monkeypatch.setattr(runtime, "execute_task", fail)
    state = runtime.run_once("backup", data_root=tmp_path)
    assert state["status"] == "FAILED"
    assert state["error_type"] == "RuntimeError"
    assert "credential-like-message" not in json.dumps(state)
    assert runtime.health("backup", data_root=tmp_path)["reason"] == "TASK_NOT_SUCCESSFUL"


def test_partial_task_is_unhealthy(monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "execute_task", lambda task, data_root: {"status": "PARTIAL"})
    runtime.run_once("collect", data_root=tmp_path)
    assert runtime.health("collect", data_root=tmp_path)["status"] == "UNHEALTHY"


def test_collection_summary_keeps_bounded_failure_diagnostics():
    result = runtime._summarize_collection({
        "date": "2026-08-22",
        "total_prices": 0,
        "providers": {
            "baostock_cn": {
                "failed_symbols": [
                    {"symbol": f"60{i:04d}", "reason": "PROVIDER_EMPTY"}
                    for i in range(7)
                ],
                "basic_failures": [{"symbol": "000333", "reason": "INCOMPLETE_DAILY_BASIC"}],
                "error": "",
            }
        },
    })
    assert result["failed_providers"] == ["baostock_cn"]
    assert result["failure_reasons"]["baostock_cn"] == {
        "PROVIDER_EMPTY": 7, "INCOMPLETE_DAILY_BASIC": 1,
    }
    assert result["failed_symbol_samples"]["baostock_cn"] == [
        "600000", "600001", "600002", "600003", "600004"
    ]


def _mock_collection(monkeypatch, payload):
    from data_provider.scheduler import CollectorScheduler

    monkeypatch.setattr(CollectorScheduler, "__init__", lambda self, **kwargs: None)
    monkeypatch.setattr(CollectorScheduler, "close", lambda self: None)
    monkeypatch.setattr(CollectorScheduler, "run_daily", lambda self: payload)


def test_empty_and_validation_failures_make_task_partial(monkeypatch, tmp_path):
    _mock_collection(monkeypatch, {
        "total_prices": 0,
        "providers": {"yfinance_hk": {
            "empty_results": ["0700.HK"], "validation_failures": ["0005.HK"],
        }},
    })
    state = runtime.run_once("collect", data_root=tmp_path)
    assert state["status"] == "PARTIAL"
    assert state["result"]["failure_reasons"]["yfinance_hk"] == {
        "PROVIDER_EMPTY": 1, "VALIDATION_ERROR": 1,
    }
    assert state["result"]["failed_symbol_samples"]["yfinance_hk"] == ["0700.HK", "0005.HK"]


def test_deprecated_source_makes_task_partial_and_unhealthy(monkeypatch, tmp_path):
    _mock_collection(monkeypatch, {
        "total_prices": 10,
        "providers": {
            "baostock_cn": {"skipped": "deprecated_source"},
            "yfinance_hk": {"prices": 10},
        },
    })
    state = runtime.run_once("collect", data_root=tmp_path)
    assert state["status"] == "PARTIAL"
    assert state["result"]["failure_reasons"] == {
        "baostock_cn": {"SKIPPED_deprecated_source": 1}
    }
    assert runtime.health("collect", data_root=tmp_path)["status"] == "UNHEALTHY"


def test_public_runtime_write_lock_reuses_shared_lock_path(tmp_path):
    with runtime.runtime_write_lock(tmp_path) as first:
        with runtime.runtime_write_lock(tmp_path) as second:
            assert first is True
            assert second is False
    assert (tmp_path / "runtime" / "foundf-runtime.lock").is_file()


def test_windows_lock_branch_uses_byte_range_lock(monkeypatch, tmp_path):
    calls = []
    fake = types.SimpleNamespace(
        LK_NBLCK=1,
        LK_UNLCK=2,
        locking=lambda fd, mode, count: calls.append((mode, count)),
    )
    monkeypatch.setitem(sys.modules, "msvcrt", fake)
    with (tmp_path / "windows-lock").open("a+", encoding="utf-8") as handle:
        assert runtime._try_lock(handle, windows=True) is True
        runtime._unlock(handle, windows=True)
    assert calls == [(1, 1), (2, 1)]


def test_second_caller_preserves_running_owner_state(tmp_path):
    path = tmp_path / "runtime" / "collect.json"
    runtime._atomic_json(path, {"status": "RUNNING", "owner": "first"})
    before = path.read_bytes()
    with runtime.runtime_write_lock(tmp_path) as acquired:
        assert acquired
        assert runtime.run_once("collect", data_root=tmp_path)["status"] == "LOCK_BUSY"
    assert path.read_bytes() == before


def test_lock_busy_does_not_overwrite_active_receipt(monkeypatch, tmp_path):
    stamp = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()
    active = {
        "schema_version": runtime.STATE_SCHEMA,
        "task": "collect",
        "status": "RUNNING",
        "execution_status": "RUNNING",
        "started_at": stamp,
        "heartbeat_at": stamp,
        "run_id": "collect-active",
    }
    path = tmp_path / "runtime" / "collect.json"
    path.parent.mkdir()
    path.write_text(json.dumps(active), encoding="utf-8")

    def busy(task, *, data_root=None):
        return {
            "schema_version": runtime.STATE_SCHEMA,
            "task": task,
            "status": "LOCK_BUSY",
            "heartbeat_at": stamp,
        }

    monkeypatch.setattr(runtime, "run_once", busy)
    monkeypatch.setattr(runtime.time, "sleep", lambda _: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        runtime.run_loop(
            "collect", schedule_time="00:00", timezone_name="Asia/Shanghai",
            poll_seconds=1, data_root=tmp_path, automation_enabled=True,
        )
    except KeyboardInterrupt:
        pass
    assert json.loads(path.read_text(encoding="utf-8")) == active


def test_backup_task_normalizes_created_to_completed(tmp_path):
    InvestmentEventStore(data_root=tmp_path).initialize()
    _seed_restorable_inputs(tmp_path)
    result = runtime.execute_task("backup", data_root=tmp_path)
    assert result["status"] == "COMPLETED"
    assert result["creation_status"] == "CREATED"
    assert result["verification"] == "VALID"


def test_runtime_projection_is_read_only_and_trade_disabled(monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "execute_task", lambda task, data_root: {"status": "COMPLETED"})
    runtime.run_once("collect", data_root=tmp_path)
    projection = runtime.load_runtime_status(data_root=tmp_path)
    assert projection["status"] == "DEGRADED"
    assert projection["automatic_trade_allowed"] is False
    assert projection["trusted_review_scheduled"] is False
    assert projection["ai_review_scheduled"] is False


def test_review_task_never_calls_llm_or_allows_trading(monkeypatch, tmp_path):
    class Review:
        def __init__(self, **_kwargs):
            pass

        def generate(self):
            return {"status": "BLOCKED_DATA", "review_gate": {"blockers": ["PORTFOLIO_EMPTY"]}}

        def save(self, _report):
            return tmp_path / "portfolio.md"

    monkeypatch.setattr("portfolio_ai.daily.DailyPortfolioIntelligence", Review)
    result = runtime.execute_task("review", data_root=tmp_path)
    assert result["status"] == "COMPLETED"
    assert result["llm_called"] is False
    assert result["automatic_trade_allowed"] is False


def test_run_loop_clears_stale_disabled_status_when_enabled(monkeypatch, tmp_path):
    state_dir = tmp_path / "runtime"
    state_dir.mkdir()
    (state_dir / "collect.json").write_text(json.dumps({
        "status": "DISABLED", "automation_enabled": False,
    }), encoding="utf-8")

    def stop_after_first_tick(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(runtime.time, "sleep", stop_after_first_tick)
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    future_hour = (now.hour + 1) % 24
    try:
        runtime.run_loop(
            "collect", schedule_time=f"{future_hour:02d}:00",
            timezone_name="Asia/Shanghai", poll_seconds=1,
            data_root=tmp_path, automation_enabled=True,
        )
    except KeyboardInterrupt:
        pass
    saved = json.loads((state_dir / "collect.json").read_text())
    assert saved["status"] == "WAITING"
    assert saved["automation_enabled"] is True


def test_run_loop_records_bounded_retry_instead_of_tight_loop(monkeypatch, tmp_path):
    calls = []

    def failed_run(task, *, data_root=None):
        calls.append(task)
        now = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()
        return {
            "schema_version": runtime.STATE_SCHEMA, "task": task,
            "status": "FAILED", "finished_at": now, "heartbeat_at": now,
        }

    monkeypatch.setattr(runtime, "run_once", failed_run)
    monkeypatch.setattr(runtime.time, "sleep", lambda _: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        runtime.run_loop(
            "backup", schedule_time="00:00", timezone_name="Asia/Shanghai",
            poll_seconds=1, data_root=tmp_path, automation_enabled=True,
        )
    except KeyboardInterrupt:
        pass
    state = json.loads((tmp_path / "runtime" / "backup.json").read_text())
    assert calls == ["backup"]
    assert state["retry_attempts"] == 1
    assert datetime.fromisoformat(state["next_retry_at"]) > datetime.now(ZoneInfo("Asia/Shanghai"))


def test_run_loop_clears_retry_after_daily_attempts_exhausted(monkeypatch, tmp_path):
    zone = ZoneInfo("Asia/Shanghai")
    now = datetime.now(zone)
    state_dir = tmp_path / "runtime"
    state_dir.mkdir()
    (state_dir / "collect.json").write_text(json.dumps({
        "status": "PARTIAL", "finished_at": now.isoformat(),
        "heartbeat_at": now.isoformat(), "retry_attempts": runtime.MAX_DAILY_ATTEMPTS - 1,
        "next_retry_at": (now - timedelta(minutes=1)).isoformat(),
    }), encoding="utf-8")

    def failed_run(task, *, data_root=None):
        return {
            "schema_version": runtime.STATE_SCHEMA, "task": task, "status": "PARTIAL",
            "finished_at": datetime.now(zone).isoformat(),
            "heartbeat_at": datetime.now(zone).isoformat(),
        }

    monkeypatch.setattr(runtime, "run_once", failed_run)
    monkeypatch.setattr(runtime.time, "sleep", lambda _: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        runtime.run_loop(
            "collect", schedule_time="00:00", timezone_name="Asia/Shanghai",
            poll_seconds=1, data_root=tmp_path, automation_enabled=True,
        )
    except KeyboardInterrupt:
        pass
    state = json.loads((state_dir / "collect.json").read_text())
    assert state["retry_attempts"] == runtime.MAX_DAILY_ATTEMPTS
    assert state["next_retry_at"] is None
    assert datetime.fromisoformat(state["next_run_at"]) > now


def test_run_loop_does_not_rerun_after_restart_same_day(monkeypatch, tmp_path):
    state_dir = tmp_path / "runtime"
    state_dir.mkdir()
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    (state_dir / "collect.json").write_text(json.dumps({
        "status": "COMPLETED", "automation_enabled": True,
        "finished_at": f"{today}T09:18:14+00:00",
        "heartbeat_at": f"{today}T09:18:14+00:00",
    }), encoding="utf-8")
    executed = []

    def fake_run_once(task, *, data_root=None):
        executed.append(task)
        return {"status": "COMPLETED"}

    monkeypatch.setattr(runtime, "run_once", fake_run_once)
    monkeypatch.setattr(runtime.time, "sleep", lambda _: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        runtime.run_loop(
            "collect", schedule_time="00:01", timezone_name="Asia/Shanghai",
            poll_seconds=1, data_root=tmp_path, automation_enabled=True,
        )
    except KeyboardInterrupt:
        pass
    assert executed == []
