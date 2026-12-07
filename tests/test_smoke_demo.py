from __future__ import annotations

import json

import pytest

from scripts import smoke_demo


class FakeResponse:
    status = 200

    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


def test_connection_reset_is_retryable_and_later_success_is_returned(monkeypatch):
    calls = []

    def flaky_urlopen(url, timeout):
        calls.append(url)
        if len(calls) == 1:
            raise ConnectionResetError(104, "reset by peer")
        return FakeResponse(b"{}")

    monkeypatch.setattr(smoke_demo.urllib.request, "urlopen", flaky_urlopen)
    first_code, _ = smoke_demo.get("http://127.0.0.1:18000/api/status")
    second_code, body = smoke_demo.get("http://127.0.0.1:18000/api/status")
    assert first_code == 0
    assert second_code == 200
    assert body == b"{}"
    assert len(calls) == 2


def test_main_retries_transient_resets_without_weakening_final_assertions(monkeypatch):
    responses = iter([
        (0, b"reset"),
        (0, b"reset"),
        (200, json.dumps({"version": "test"}).encode()),
        (200, json.dumps({"version": "test"}).encode()),
        (200, json.dumps({
            "dataset": {"synthetic": True},
            "walk_forward": {"windows": [{"net_return": 0.01}]},
            "research_only": True,
            "automatic_trade_allowed": False,
        }).encode()),
        (200, b"<title>Synthetic research demo</title>"),
    ])
    calls = []

    def fake_get(url):
        calls.append(url)
        return next(responses)

    monkeypatch.setattr(smoke_demo, "get", fake_get)
    assert smoke_demo.main() == 0
    assert len(calls) == 6
    assert calls[-1].endswith("/demo")


def test_readiness_never_succeeds_after_persistent_failure(monkeypatch):
    monkeypatch.setattr(smoke_demo, "get", lambda _url: (0, b"reset"))
    monkeypatch.setattr(smoke_demo.time, "sleep", lambda _seconds: None)
    with pytest.raises(RuntimeError, match="did not become ready"):
        smoke_demo.main()
