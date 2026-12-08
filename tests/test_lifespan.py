"""Regression tests for the FastAPI lifespan startup/shutdown handling."""

import asyncio

from fastapi.testclient import TestClient

import api.main as main


def test_collector_disabled_by_default(monkeypatch):
    monkeypatch.delenv("MARKET_WATCH_ENABLED", raising=False)
    with TestClient(main.app):
        assert "market_watch_task" not in main.engines
    assert "market_watch_task" not in main.engines


def test_collector_not_started_when_flag_is_false(monkeypatch):
    monkeypatch.setenv("MARKET_WATCH_ENABLED", "false")
    with TestClient(main.app):
        assert "market_watch_task" not in main.engines


def test_collector_starts_and_is_cancelled_on_shutdown(monkeypatch):
    monkeypatch.setenv("MARKET_WATCH_ENABLED", "true")

    async def fake_loop():
        await asyncio.sleep(3600)

    # Replace the real loop so no network or database work happens.
    monkeypatch.setattr(main, "_market_watch_loop", fake_loop)

    with TestClient(main.app):
        task = main.engines["market_watch_task"]
        assert not task.done()

    assert task.cancelled()
    assert "market_watch_task" not in main.engines
