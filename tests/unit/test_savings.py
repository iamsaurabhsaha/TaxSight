"""2025 savings screening, money handling, and interview regression cases."""

from unittest.mock import Mock

import pytest

from ai_tax_prep.cli.savings import review_savings
from ai_tax_prep.core.interview_engine import InterviewEngine
from ai_tax_prep.core.tax_profile import CapitalGain, Dependent, SelfEmploymentIncome, TaxProfile, W2Income
from ai_tax_prep.documents.parser import DocumentParser
from ai_tax_prep.tax.custom_calcs import calculate_se_tax_detail
from ai_tax_prep.tax.engine import TaxCalculationUnavailableError
from ai_tax_prep.tax.policyengine_adapter import build_household
from ai_tax_prep.tax.savings import apply_savings_amount, savings_questions
from tests.unit.test_tax_engine import _engine, _profile, _successful_pe_result


def questions(profile, agi=None):
    return {q.id: q for q in savings_questions(profile, agi)}


def test_interview_requires_year_end_age_instead_of_guessing():
    engine = object.__new__(InterviewEngine)
    engine.profile = TaxProfile()
    assert not engine._apply_extracted_data("personal_info", {"state_of_residence": "TX", "is_65_or_older": False})
    assert engine.profile.personal_info.age == 0
    assert engine._apply_extracted_data("personal_info", {"state_of_residence": "tx", "age": "52"})
    assert engine.profile.personal_info.age == 52


@pytest.mark.parametrize(
    ("status", "ceiling"), [("single", 39500), ("head_of_household", 59250), ("married_filing_jointly", 79000)]
)
def test_saver_exact_ceiling_and_follow_up(status, ceiling):
    profile = _profile(filing_status=status)
    assert "saver" in questions(profile, ceiling)
    assert "saver" not in questions(profile, ceiling + 1)
    profile.interview_state.savings_answers["saver"] = "follow_up"
    assert questions(profile, ceiling + 1)["saver"].answer == "follow_up"


def test_personalized_by_state_dependents_income_and_existing_adjustments():
    profile = _profile(state="TX", age=68)
    profile.personal_info.dependents = [Dependent(age=13)]
    profile.adjustments.hsa_contributions = 500
    profile.income.self_employment = [SelfEmploymentIncome(gross_income=5000)]
    checks = questions(profile)
    assert {"senior", "care", "child_credit", "business_expenses", "self_employment_health_insurance"} <= checks.keys()
    assert "hsa_contributions" not in checks
    assert "sales tax" in checks["state_local_taxes"].prompt
    assert all(q.source.startswith("https://www.irs.gov/") for q in checks.values())
    profile.personal_info.dependents[0].age = 14
    assert "care" not in questions(profile)
    profile.personal_info.filing_status = "married_filing_separately"
    assert not {"senior", "pay", "student_loan_interest", "tuition"} & questions(profile).keys()


@pytest.mark.parametrize(
    ("key", "amount"),
    [
        ("tuition", 1000),
        ("ira_contributions", 7001),
        ("educator_expenses", 301),
        ("hsa_contributions", 8551),
        ("charitable_cash", 0),
        ("mortgage_interest", 1.111),
        ("unknown", 100),
    ],
)
def test_review_only_and_invalid_amounts_cannot_change_profile(key, amount):
    profile = _profile()
    before = profile.to_json()
    with pytest.raises(ValueError):
        apply_savings_amount(profile, key, amount)
    assert profile.to_json() == before


def test_zero_impact_and_no_duplicate_adjustments():
    profile = _profile()
    engine = _engine()
    result = engine.what_if(profile, {"savings_id": "charitable_cash", "savings_amount": 100})
    assert result["difference"]["total_tax_change"] == 0
    assert not profile.itemized_deductions.charitable_cash
    apply_savings_amount(profile, "charitable_cash", 100)
    assert "charitable_cash" not in questions(profile)
    with pytest.raises(ValueError):
        apply_savings_amount(profile, "charitable_cash", 100)


@pytest.mark.parametrize(("status", "loss"), [("single", 3000), ("married_filing_separately", 1500)])
def test_signed_capital_netting_and_federal_loss_limit(status, loss):
    profile = _profile(filing_status=status, wages=72000)
    profile.income.capital_gains = [CapitalGain(proceeds=5000, is_long_term=True), CapitalGain(cost_basis=14000)]
    filer = build_household(profile)["people"]["filer"]
    assert filer["short_term_capital_gains"]["2025"] == -14000
    assert filer["long_term_capital_gains"]["2025"] == 5000
    assert "capital_losses" not in filer
    assert _engine().calculate(profile, persist=False)["agi"] == 72000 - loss


def test_ordinary_nonfarm_schedule_se_threshold():
    p = _profile()
    p.income.self_employment = [SelfEmploymentIncome(gross_income=433)]
    assert calculate_se_tax_detail(p)["total_se_tax"] == 0
    p.income.self_employment[0].gross_income = 434
    assert calculate_se_tax_detail(p)["total_se_tax"] > 0


def test_small_w2_state_withholding_and_multiple_loans():
    p = _profile()
    p.income.w2s = [W2Income(employer_name="A", wages=30000)]
    parser = object.__new__(DocumentParser)
    parser.apply_to_profile({"employer_name": "A", "wages": 0, "state_tax": 30}, "w2", p)
    for interest in (100, 200):
        parser.apply_to_profile({"student_loan_interest": interest}, "1098_e", p)
    assert p.payments.state_withholding == 30
    assert p.adjustments.student_loan_interest == 300


def test_calculation_rejects_bad_numbers_and_inconsistent_engines(monkeypatch):
    response = _successful_pe_result()
    response["agi"] = float("nan")
    monkeypatch.setattr("ai_tax_prep.tax.engine.calculate_local", lambda _: response)
    with pytest.raises(TaxCalculationUnavailableError):
        _engine("local").calculate(_profile(), persist=False)
    monkeypatch.setattr(
        "ai_tax_prep.tax.engine.calculate_local",
        Mock(side_effect=[_successful_pe_result(), {"success": False, "error": "unavailable"}]),
    )
    with pytest.raises(TaxCalculationUnavailableError, match="engine changed"):
        _engine("local").what_if(_profile(), {"additional_income": 1000})


@pytest.mark.parametrize(("confirm", "saved"), [("yes", 500), ("no", 0)])
def test_terminal_savings_review_requires_confirmation(confirm, saved):
    profile = _profile()
    console = Mock()
    console.input.side_effect = ["yes", "yes", "500", confirm, "stop"]
    save = Mock()
    review_savings(profile, _engine(), save, console)
    assert profile.adjustments.hsa_contributions == saved
    save.assert_called_once()


def test_installed_policyengine_integration():
    pytest.importorskip("policyengine_us")
    profile = _profile(state="TX", wages=72000)
    result = _engine("local").what_if(profile, {"savings_id": "student_loan_interest", "savings_amount": 1000})
    assert result["scenario"]["engine_used"] == "policyengine_local"
    assert result["difference"]["total_tax_change"] == pytest.approx(-220, abs=0.01)
    assert not profile.adjustments.student_loan_interest


def test_mortgage_answer_prioritizes_escrow_follow_up_and_skips_recorded_interest():
    profile = _profile(state="NJ")
    profile.income.w2s[0].state_withholding = 522.31
    apply_savings_amount(profile, "mortgage_interest", 19000)
    checks = savings_questions(profile)
    assert checks[0].id == "state_local_taxes"
    assert "escrow" in checks[0].reason and "$522.31" in checks[0].reason
    assert not any(q.id == "mortgage_interest" for q in checks)


def test_mixed_balances_are_explained_separately():
    text = _engine().explain_results(
        {
            "federal_refund_or_owed": -450,
            "state_refund_or_owed": 500,
            "total_refund_or_owed": 50,
        }
    )
    assert "federal amount owed is $450.00" in text
    assert "state refund is $500.00" in text
    assert "combined refund" not in text
