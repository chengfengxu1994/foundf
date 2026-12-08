from __future__ import annotations

from portfolio_manager.investor_profile import InvestorProfileEngine


def complete_profile(**overrides):
    raw = {
        "confirmed": True,
        "goal_type": "LONG_TERM_WEALTH",
        "horizon_years": 15,
        "monthly_essential_expense_cny": 5000,
        "emergency_fund_months": 6,
        "known_cash_need_12m_cny": 20000,
        "income_stability": "HIGH",
        "max_acceptable_drawdown": 0.20,
        "loss_reaction": "HOLD",
        "investment_experience": "MEDIUM",
        "planned_monthly_contribution_cny": 5000,
        "assessed_at": "2026-07-23",
    }
    raw.update(overrides)
    return raw


def test_unconfirmed_or_incomplete_profile_never_activates():
    result = InvestorProfileEngine().assess({}, 1_000_000, "2026-07-23")
    assert result["activation_ready"] is False
    assert "REQUIRED_FIELDS_MISSING" in result["errors"]
    assert "CLIENT_CONFIRMATION_REQUIRED" in result["errors"]


def test_effective_profile_uses_more_conservative_dimension():
    result = InvestorProfileEngine().assess(
        complete_profile(
            max_acceptable_drawdown=0.06,
            loss_reaction="SELL_ALL",
            investment_experience="LOW",
        ),
        1_000_000,
        "2026-07-23",
    )
    assert result["capacity_score"] > result["willingness_score"]
    assert result["effective_score"] == result["willingness_score"]
    assert result["profile_level"] == "CAPITAL_PRESERVATION"
    assert result["activation_ready"] is True


def test_near_term_liquidity_need_caps_risk_profile():
    result = InvestorProfileEngine().assess(
        complete_profile(
            monthly_essential_expense_cny=20_000,
            emergency_fund_months=12,
            known_cash_need_12m_cny=200_000,
            max_acceptable_drawdown=0.40,
            loss_reaction="BUY_MORE",
            investment_experience="HIGH",
        ),
        1_000_000,
        "2026-07-23",
    )
    policy = result["proposed_allocation_policy"]
    assert result["profile_level"] == "CAPITAL_PRESERVATION"
    assert policy["min_liquidity_amount"] == 440_000
    assert policy["targets"]["LIQUIDITY"] == 0.44


def test_expired_profile_requires_reassessment():
    result = InvestorProfileEngine().assess(
        complete_profile(assessed_at="2024-01-01"),
        1_000_000,
        "2026-07-23",
    )
    assert result["activation_ready"] is False
    assert "PROFILE_REVIEW_OVERDUE" in result["errors"]
