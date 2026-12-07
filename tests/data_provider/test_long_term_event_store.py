from __future__ import annotations

import json

import pytest

from foundf_db.event_store import InvestmentEventStore
from foundf_db.research_report_store import ResearchReportStore
from foundf_db.warehouse import Warehouse


def _event_payload():
    return {
        "occurred_at": "2026-07-23T08:00:00+08:00",
        "event_type": "COMPANY",
        "scope": "COMPANY",
        "title": "示例公司发布半年报",
        "summary": "收入增长但现金流承压，需等待正式财报复核。",
        "details": "这是用户撰写的结构化分析，不是搜索摘要。",
        "materiality_score": 80,
        "risk_score": 65,
        "confidence_score": 70,
        "market_regime": "RISK_OFF",
        "expected_horizon": "90D",
        "asset_links": [
            {
                "symbol": "00700",
                "relation_type": "DIRECT",
                "impact_direction": "MIXED",
                "impact_channels": ["REVENUE", "CASH_FLOW"],
                "expected_effect": "盈利改善但估值可能受现金流压制",
                "confidence_score": 60,
            }
        ],
        "evidence": [
            {
                "provider": "hkex",
                "title": "正式公告",
                "url": "https://www.hkexnews.hk/announcement/1",
                "content": "获准存储的公告摘要",
                "published_at": "2026-07-23T07:00:00+08:00",
                "authority_level": "PRIMARY",
                "license_mode": "OFFICIAL_PUBLICATION",
                "storage_allowed": True,
            },
            {
                "provider": "brave_search",
                "title": "瞬时搜索摘要",
                "url": "https://news.example/report",
                "snippet": "不得写入 NAS 的摘要",
                "authority_level": "DISCOVERY_ONLY",
                "license_mode": "TRANSIENT",
                "storage_allowed": False,
            },
        ],
    }


def test_event_archive_is_traceable_and_respects_storage_rights(tmp_path):
    store = InvestmentEventStore(data_root=tmp_path)
    with pytest.raises(PermissionError):
        store.ingest_event(_event_payload(), confirmation_reference="")

    result = store.ingest_event(
        _event_payload(), confirmation_reference="user-request-2026-07-23"
    )
    assert result["status"] == "CREATED"
    assert result["verification_status"] == "CORROBORATED"
    assert result["decision_eligible"] is True

    detail = store.get_event(result["event_id"])
    assert detail is not None
    assert len(detail["evidence"]) == 2
    transient = next(
        item for item in detail["evidence"] if item["storage_allowed"] is False
    )
    assert transient["source_title"] is None
    assert transient["source_url"] is None

    event_file = tmp_path / result["archive_relpath"] / "event_v1.json"
    archived = event_file.read_text(encoding="utf-8")
    assert "不得写入 NAS 的摘要" not in archived
    assert len(list((event_file.parent / "evidence").glob("*.json"))) == 1

    duplicate = store.ingest_event(
        _event_payload(), confirmation_reference="repeat-confirmation"
    )
    assert duplicate["status"] == "EXISTS"


def test_outcome_and_lesson_preserve_review_gate(tmp_path):
    store = InvestmentEventStore(data_root=tmp_path)
    event = store.ingest_event(
        _event_payload(), confirmation_reference="event-confirmed"
    )
    review = store.record_outcome(
        event["event_id"],
        {
            "review_date": "2026-10-31",
            "horizon_days": 100,
            "observed_outcome": "现金流随后改善，但股价弱于基准。",
            "asset_return": -0.05,
            "benchmark_return": 0.02,
            "thesis_result": "PARTIAL",
            "causal_confidence": 45,
            "lesson": "单季现金流压力需要连续两个报告期复核。",
            "data_as_of": "2026-10-31",
        },
        confirmation_reference="review-confirmed",
    )
    assert review["status"] == "CREATED"

    with pytest.raises(PermissionError):
        store.create_lesson(
            {
                "pattern_name": "现金流连续验证",
                "event_type": "COMPANY",
                "applicable_conditions": "利润增长但经营现金流下降",
                "invalidation_conditions": "后续现金流恢复且应收稳定",
                "evidence_event_ids": [event["event_id"]],
                "sample_size": 1,
                "status": "PRODUCTION_REFERENCE",
                "human_confirmed": False,
            },
            confirmation_reference="lesson-confirmed",
        )


def test_research_report_claims_are_scored_not_assumed(tmp_path):
    store = ResearchReportStore(data_root=tmp_path)
    institution = store.register_institution(
        "示例研究机构",
        aliases=["示例证券研究所"],
        confirmation_reference="institution-confirmed",
    )
    report = store.ingest_report(
        {
            "institution_id": institution["institution_id"],
            "title": "示例公司未来三个月展望",
            "published_at": "2026-01-01T09:00:00+08:00",
            "source_url": "https://research.example/report/1",
            "license_mode": "USER_AUTHORIZED",
            "storage_allowed": False,
            "raw_content": "无存储许可的研报原文不得落盘",
            "user_synthesis": "用户自己的观点摘要",
            "claims": [
                {
                    "symbol": "00700",
                    "claim_type": "DIRECTION",
                    "claim_summary": "预计未来三个月跑赢恒生指数",
                    "direction": "BULLISH",
                    "benchmark_symbol": "HSI",
                    "horizon_date": "2026-04-01",
                    "confidence_score": 70,
                }
            ],
        },
        confirmation_reference="report-confirmed",
    )
    report_path = tmp_path / report["archive_relpath"] / "report_v1.json"
    assert "无存储许可的研报原文不得落盘" not in report_path.read_text(
        encoding="utf-8"
    )

    outcome = store.evaluate_claim(
        report["claim_ids"][0],
        {
            "data_as_of": "2026-04-01",
            "asset_return": -0.10,
            "benchmark_return": 0.02,
            "evaluation_source": "validated_daily_price",
        },
        confirmation_reference="outcome-confirmed",
    )
    assert outcome["claim_result"] == "WRONG"
    assert outcome["institution_score"]["recommended_status"] == "INSUFFICIENT_SAMPLE"
    assert store.list_institutions()[0]["status"] == "ACTIVE"


def test_external_collection_only_queues_candidate(tmp_path):
    store = InvestmentEventStore(data_root=tmp_path)
    queued = store.queue_external_candidate(
        {
            "detected_at": "2026-07-23T12:00:00+00:00",
            "query_hash": "a" * 64,
            "assessment": {
                "status": "DISCOVERY_ONLY",
                "decision_eligible": False,
                "evidence_count": 3,
            },
            "stored_count": 0,
            "provider_status": {"brave_search": "OK:3"},
            "audit_relpath": "raw/external_evidence/audit_2026-07-23.jsonl",
        },
        confirmation_reference="EXTERNAL_INTELLIGENCE_ENABLED",
    )
    assert queued["review_status"] == "PENDING"
    warehouse = Warehouse(tmp_path / "finance.duckdb")
    row = warehouse.query("SELECT * FROM event_candidate")[0]
    assert row["decision_eligible"] is False
    assert row["review_status"] == "PENDING"
    assert warehouse.query("SELECT COUNT(*) AS n FROM investment_event")[0]["n"] == 0
    warehouse.close()


def test_bad_track_record_recommends_block_but_needs_human_confirmation(tmp_path):
    store = ResearchReportStore(data_root=tmp_path)
    institution = store.register_institution(
        "长期低准确率样本机构",
        confirmation_reference="institution-confirmed",
    )
    iid = institution["institution_id"]
    warehouse = Warehouse(tmp_path / "finance.duckdb")
    warehouse.init()
    for index in range(20):
        report_id = f"report_{index}"
        claim_id = f"claim_{index}"
        warehouse.insert(
            "research_report",
            [
                {
                    "report_id": report_id,
                    "institution_id": iid,
                    "title": f"报告 {index}",
                    "published_at": "2025-01-01",
                    "license_mode": "TEST",
                    "storage_allowed": False,
                    "archive_relpath": f"test/{index}",
                    "content_hash": f"hash_{index}",
                }
            ],
        )
        warehouse.insert(
            "research_claim",
            [
                {
                    "claim_id": claim_id,
                    "report_id": report_id,
                    "symbol": "TEST",
                    "claim_type": "DIRECTION",
                    "claim_summary": "测试",
                    "direction": "BULLISH",
                    "horizon_date": "2025-02-01",
                    "confidence_score": 80,
                }
            ],
        )
        warehouse.insert(
            "research_claim_outcome",
            [
                {
                    "outcome_id": f"outcome_{index}",
                    "claim_id": claim_id,
                    "evaluated_at": "2025-02-02",
                    "data_as_of": "2025-02-01",
                    "direction_correct": False,
                    "result": "WRONG",
                    "evaluation_source": "golden",
                }
            ],
        )
    warehouse.close()

    score = store.recalculate_institution_score(iid)
    assert score["recommended_status"] == "BLOCK_REVIEW"
    assert score["evidence_weight"] == 0.25
    assert store.list_institutions()[0]["status"] == "ACTIVE"

    blocked = store.set_institution_status(
        iid,
        "BLOCKED",
        reason="20 个到期方向主张均未通过固定基准验证",
        confirmation_reference="human-block-confirmed",
    )
    assert blocked["status"] == "BLOCKED"
    assert blocked["human_confirmed"] is True
