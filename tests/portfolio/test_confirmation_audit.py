import json

from portfolio_manager.confirmation_audit import record_explicit_confirmation


def test_no_confirmation_means_no_write(tmp_path):
    path = tmp_path / "audit.jsonl"
    result = record_explicit_confirmation(
        {"plan": 1},
        action_type="rebalance_plan",
        actor="USER",
        confirmed=False,
        confirmation_text="",
        audit_path=path,
    )
    assert result["recorded"] is False
    assert path.exists() is False


def test_exact_confirmation_records_hash_but_never_trade_authority(tmp_path):
    path = tmp_path / "audit.jsonl"
    result = record_explicit_confirmation(
        {"plan": 1},
        action_type="rebalance_plan",
        actor="USER",
        confirmed=True,
        confirmation_text="CONFIRM REBALANCE_PLAN",
        audit_path=path,
    )
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert result["recorded"] is True
    assert stored["payload_hash"]
    assert stored["execution_authorized"] is False
