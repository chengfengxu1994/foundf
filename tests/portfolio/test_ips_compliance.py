import pytest

from portfolio_manager.compliance_lint import lint_advice, lint_advice_batch
from portfolio_manager.ips import InvestmentPolicyStatement, explain_violation


def valid_advice(index=0):
    return {
        "text": f"建议 {index}：暂停增加超限行业，等待数据复核。",
        "rule_ids": ["RISK.SECTOR.MAX"],
        "data_as_of": "2026-07-23",
        "uncertainty": "基金持仓披露可能滞后。",
        "ips_clause_ids": ["IPS-3.1"],
    }


def test_ips_must_have_unique_clauses():
    with pytest.raises(ValueError):
        InvestmentPolicyStatement.from_mapping(
            {"clauses": [{"id": "X"}, {"id": "X"}]}
        )


def test_ips_remains_draft_until_explicit_confirmation():
    ips = InvestmentPolicyStatement.load()
    assert ips.as_api()["status"] == "DRAFT_UNCONFIRMED"
    assert ips.clause("IPS-3.1")["title"] == "集中度"


def test_explanation_contains_rule_data_contribution_and_ips():
    explanation = explain_violation(
        {
            "rule_id": "RISK.SECTOR.MAX",
            "current_value": 0.3,
            "threshold": 0.25,
            "excess": 0.05,
            "affected_holdings": ["ETF"],
            "recommended_action": "暂停新增",
        },
        contributions=[{"symbol": "ETF", "contribution": 0.3}],
        data_as_of="2026-07-23",
        lookthrough_method="ISSUER_DISCLOSURE",
        ips_clause_ids=["IPS-3.1"],
    )
    assert explanation["contributions"][0]["contribution"] == 0.3
    assert explanation["ips_clause_ids"] == ["IPS-3.1"]
    assert explanation["uncertainty"]


def test_random_sample_of_ten_traceable_advices_passes():
    result = lint_advice_batch([valid_advice(index) for index in range(10)])
    assert result["passed"] is True
    assert result["checked"] == 10
    assert result["failed"] == 0


def test_profit_promise_and_missing_metadata_are_blocked():
    result = lint_advice({"text": "该产品稳赚不赔，必涨。"})
    assert result["passed"] is False
    assert "PROMISE_GUARANTEED_RETURN" in result["violations"]
    assert "PROMISE_PRICE_DIRECTION" in result["violations"]
    assert "TRACEABILITY_RULE_IDS_MISSING" in result["violations"]


def test_normal_risk_disclaimer_is_not_false_positive():
    assert lint_advice(valid_advice())["passed"] is True
