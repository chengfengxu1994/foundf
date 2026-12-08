from __future__ import annotations

import base64
import hashlib
import hmac
import json

import pytest

from api.auth import AuthManager, client_rate_key, hash_password, verify_password


def manager():
    return AuthManager(
        enabled=True,
        username="client",
        password_hash=hash_password("a-long-demo-password"),
        secret_key="x" * 48,
        session_seconds=60,
    )


def test_password_hash_is_salted_and_verifiable():
    first = hash_password("a-long-demo-password")
    second = hash_password("a-long-demo-password")
    assert first != second
    assert verify_password("a-long-demo-password", first) is True
    assert verify_password("wrong-password", first) is False


def test_signed_session_rejects_tampering_and_expiry():
    auth = manager()
    token = auth.issue_session(now=100)
    assert auth.verify_session(token, now=120)["sub"] == "client"
    assert auth.verify_session(token + "tampered", now=120) is None
    assert auth.verify_session(token, now=161) is None


def test_repeated_bad_passwords_are_rate_limited():
    auth = manager()
    for _ in range(auth.max_failures):
        assert auth.authenticate("client", "wrong", "ip")[1] == "INVALID_CREDENTIALS"
    assert auth.authenticate("client", "a-long-demo-password", "ip")[1] == "RATE_LIMITED"


def test_malformed_session_tokens_fail_closed_without_exceptions():
    auth = manager()
    valid = auth.issue_session(now=100)
    for token in ("é.valid", "𝄞.invalid", "a.b.c", ".signature",
                  "payload.", "x" * 4097 + ".signature", "not-base64.sig"):
        assert auth.verify_session(token, now=120) is None
    assert auth.verify_session(valid, now=120)["sub"] == "client"


def test_signed_non_object_claims_are_rejected():
    auth = manager()
    payload = base64.urlsafe_b64encode(json.dumps(["not", "claims"]).encode()).decode().rstrip("=")
    signature = base64.urlsafe_b64encode(
        hmac.new(auth.secret_key.encode(), payload.encode(), hashlib.sha256).digest()
    ).decode().rstrip("=")
    assert auth.verify_session(f"{payload}.{signature}", now=120) is None


def test_non_ascii_wrong_username_is_invalid_and_rate_limited():
    auth = manager()
    for _ in range(auth.max_failures):
        assert auth.authenticate("错用户", "a-long-demo-password", "unicode-ip") == (
            False, "INVALID_CREDENTIALS"
        )
    assert auth.authenticate("client", "a-long-demo-password", "unicode-ip") == (
        False, "RATE_LIMITED"
    )
    assert auth.authenticate("client", "a-long-demo-password", "other-ip") == (
        True, "OK"
    )


# ── FF-LONG-D: 限流客户端键（共享桶 DoS 缺陷修补） ────────


def test_rate_key_prefers_rightmost_forwarded_for_entry():
    # 反代追加的最右项 = 真实对端；左侧条目可被客户端伪造，不采信
    assert client_rate_key("192.0.2.1", trusted_proxy_hosts="192.0.2.1", x_forwarded_for="1.2.3.4, 203.0.113.7") == "203.0.113.7"
    assert client_rate_key("192.0.2.1", trusted_proxy_hosts="192.0.2.1", x_forwarded_for="203.0.113.7") == "203.0.113.7"
    # IPv6 对端同样支持
    assert client_rate_key("192.0.2.1", trusted_proxy_hosts="192.0.2.1", x_forwarded_for="2001:db8::1") == "2001:db8::1"


def test_rate_key_falls_back_on_missing_or_invalid_forwarded_for():
    assert client_rate_key("192.0.2.5", None) == "192.0.2.5"
    assert client_rate_key("192.0.2.5", trusted_proxy_hosts="192.0.2.5", x_forwarded_for="") == "192.0.2.5"
    assert client_rate_key("192.0.2.5", trusted_proxy_hosts="192.0.2.5", x_forwarded_for="not-an-ip") == "192.0.2.5"
    assert client_rate_key("192.0.2.5", trusted_proxy_hosts="192.0.2.5", x_forwarded_for="1.2.3.4, garbage") == "192.0.2.5"
    assert client_rate_key(None, None) == "unknown"
    # 链路过长（>8 跳）视为异常，退回 host
    long_chain = ", ".join(f"192.0.2.{i}" for i in range(9))
    assert client_rate_key("192.0.2.5", long_chain) == "192.0.2.5"
    # 超长条目（非 IP 场景的防御）
    assert client_rate_key("192.0.2.5", trusted_proxy_hosts="192.0.2.5", x_forwarded_for="a" * 64) == "192.0.2.5"


def test_rate_key_gives_independent_rate_buckets_per_client():
    auth = manager()
    key_a = client_rate_key("192.0.2.1", trusted_proxy_hosts="192.0.2.1", x_forwarded_for="198.51.100.1")
    key_b = client_rate_key("192.0.2.1", trusted_proxy_hosts="192.0.2.1", x_forwarded_for="198.51.100.2")
    assert key_a != key_b
    for _ in range(auth.max_failures):
        assert auth.authenticate("client", "wrong", key_a)[1] == "INVALID_CREDENTIALS"
    # 甲被锁不牵连乙（旧行为：request.client.host 相同 → 共享桶互锁）
    assert auth.authenticate("client", "wrong", key_a)[1] == "RATE_LIMITED"
    assert auth.authenticate(
        "client", "a-long-demo-password", key_b
    )[1] == "OK"
    # 无 XFF 时退回同一地址 → 桶共享（现状兜底语义保留并被显式断言）
    assert client_rate_key("192.0.2.1", None) == client_rate_key("192.0.2.1", None)


def test_forwarded_header_is_ignored_for_untrusted_direct_clients():
    assert client_rate_key("198.51.100.10", "203.0.113.8") == "198.51.100.10"
    assert client_rate_key("127.0.0.1", "203.0.113.8") == "203.0.113.8"
    assert client_rate_key(
        "198.51.100.10", "203.0.113.8", trusted_proxy_hosts="",
    ) == "198.51.100.10"
    with pytest.raises(ValueError, match="explicit IP"):
        client_rate_key("198.51.100.10", "203.0.113.8", trusted_proxy_hosts="*")
