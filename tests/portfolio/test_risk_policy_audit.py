import json

import pytest

from portfolio_manager.risk_policy_audit import append_policy_audit, policy_hash


def test_policy_hash_is_order_independent():
    assert policy_hash({"a": 1, "b": 2}) == policy_hash({"b": 2, "a": 1})


def test_policy_change_requires_actor_reason_and_is_audited(tmp_path):
    path = tmp_path / "audit.jsonl"
    entry = append_policy_audit(
        {"policy_version": "1", "max": 0.1},
        {"policy_version": "2", "max": 0.2},
        actor="USER",
        reason="IPS 年度复核",
        approved=True,
        audit_path=path,
    )
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert entry["approved"] is True
    assert stored["changes"][0]["field"] == "max"

    with pytest.raises(ValueError):
        append_policy_audit(
            {}, {}, actor="", reason="", approved=False, audit_path=path
        )
