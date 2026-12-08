from __future__ import annotations

import json

from data_provider.external_intelligence import (
    BraveSearchProvider,
    ExternalEvidence,
    ExternalEvidenceRouter,
    GoogleCustomSearchProvider,
    InvestingAuthorizedImportProvider,
    assess_evidence,
    external_source_status,
    persist_router_result,
)
from data_provider.providers.bloomberg_provider import BloombergReferenceProvider


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_brave_search_is_discovery_only_and_transient_by_default():
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(
            {
                "web": {
                    "results": [
                        {
                            "title": "公司公告解读",
                            "url": "https://example.com/a",
                            "description": "仅为搜索摘要",
                            "page_age": "2026-07-23",
                        }
                    ]
                }
            }
        )

    provider = BraveSearchProvider(api_key="secret", http_get=get)
    items = provider.search("腾讯 财报")
    assert items[0].authority_level == "DISCOVERY_ONLY"
    assert items[0].storage_allowed is False
    assert calls[0][1]["headers"]["X-Subscription-Token"] == "secret"


def test_google_provider_requires_existing_customer_confirmation():
    provider = GoogleCustomSearchProvider(
        api_key="key",
        engine_id="cx",
        existing_customer_confirmed=False,
    )
    assert provider.available() is False
    assert provider.search("test") == []


def test_investing_import_requires_license_and_valid_domain(tmp_path):
    path = tmp_path / "investing.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": "foundf.investing_authorized.v1",
                "license_reference": "personal-export-approval",
                "items": [
                    {
                        "title": "腾讯 财报日历",
                        "url": "https://cn.investing.com/example",
                        "snippet": "腾讯 财报安排",
                        "published_at": "2026-07-23",
                    },
                    {
                        "title": "腾讯 假来源",
                        "url": "https://example.com/fake",
                        "snippet": "腾讯",
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    disabled = InvestingAuthorizedImportProvider(path, license_confirmed=False)
    assert disabled.search("腾讯") == []
    enabled = InvestingAuthorizedImportProvider(path, license_confirmed=True)
    items = enabled.search("腾讯")
    assert len(items) == 1
    assert items[0].authority_level == "AUTHORIZED_SECONDARY"
    assert items[0].storage_allowed is True


def test_search_results_alone_never_become_decision_fact():
    search = ExternalEvidence.build(
        provider="brave_search",
        title="news",
        url="https://news.example/a",
        snippet="summary",
        published_at=None,
        authority_level="DISCOVERY_ONLY",
        license_mode="TRANSIENT_SEARCH_RESULT",
        storage_allowed=False,
        query="query",
    )
    assessment = assess_evidence([search])
    assert assessment["status"] == "DISCOVERY_ONLY"
    assert assessment["decision_eligible"] is False


def test_primary_plus_independent_source_can_be_corroborated():
    primary = ExternalEvidence.build(
        provider="bloomberg",
        title="licensed",
        url="https://bloomberg.example/a",
        snippet="licensed value",
        published_at="2026-07-23",
        authority_level="LICENSED_PRIMARY",
        license_mode="SAPI",
        storage_allowed=False,
        query="query",
    )
    secondary = ExternalEvidence.build(
        provider="investing_authorized_import",
        title="secondary",
        url="https://investing.com/a",
        snippet="authorized export",
        published_at="2026-07-23",
        authority_level="AUTHORIZED_SECONDARY",
        license_mode="USER_AUTHORIZED_EXPORT",
        storage_allowed=True,
        query="query",
    )
    assessment = assess_evidence([primary, secondary])
    assert assessment["status"] == "CORROBORATED"
    assert assessment["decision_eligible"] is True


def test_persistence_respects_storage_rights(tmp_path):
    transient = ExternalEvidence.build(
        provider="brave_search",
        title="transient",
        url="https://search.example/a",
        snippet="must not persist",
        published_at=None,
        authority_level="DISCOVERY_ONLY",
        license_mode="TRANSIENT",
        storage_allowed=False,
        query="q",
    )
    allowed = ExternalEvidence.build(
        provider="investing_authorized_import",
        title="allowed",
        url="https://investing.com/a",
        snippet="authorized",
        published_at=None,
        authority_level="AUTHORIZED_SECONDARY",
        license_mode="USER_AUTHORIZED_EXPORT",
        storage_allowed=True,
        query="q",
    )
    router = ExternalEvidenceRouter([])
    result = {
        "query": "q",
        "items": [transient.__dict__, allowed.__dict__],
        "assessment": assess_evidence([transient, allowed]),
        "provider_status": {},
    }
    audit = persist_router_result(result, base_dir=tmp_path)
    evidence_file = next(tmp_path.glob("evidence_*.jsonl"))
    stored = json.loads(evidence_file.read_text(encoding="utf-8"))
    assert audit["stored_count"] == 1
    assert audit["transient_count"] == 1
    assert stored["title"] == "allowed"
    assert "must not persist" not in evidence_file.read_text(encoding="utf-8")


def test_bloomberg_is_fail_closed_without_entitlement_or_sdk():
    provider = BloombergReferenceProvider(
        enabled=True,
        entitlement_confirmed=False,
    )
    result = provider.fetch_reference(["700 HK Equity"], ["PX_LAST"])
    assert result["status"] == "UNAVAILABLE"
    assert result["items"] == []


def test_external_source_status_never_exposes_keys(monkeypatch, tmp_path):
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "do-not-return-this")
    monkeypatch.setenv("BLOOMBERG_ENABLED", "true")
    monkeypatch.setenv("BLOOMBERG_ENTITLEMENT_CONFIRMED", "false")
    status = external_source_status(investing_import_path=tmp_path / "missing.json")
    encoded = json.dumps(status)
    assert "do-not-return-this" not in encoded
    assert status["providers"]["brave_search"]["state"] == "READY"
    assert (
        status["providers"]["bloomberg"]["state"]
        == "ENTITLEMENT_NOT_CONFIRMED"
    )
    assert status["policy"]["search_results_are_facts"] is False
