"""Regression tests for the public calculation-scope assessment."""

from ai_tax_prep.core.tax_profile import (
    CapitalGain,
    Dependent,
    Income,
    ItemizedDeductions,
    PersonalInfo,
    TaxProfile,
)
from ai_tax_prep.tax.capabilities import assess_tax_profile


def _profile(**personal_overrides) -> TaxProfile:
    personal = {
        "age": 40,
        "filing_status": "single",
        "state_of_residence": "FL",
    }
    personal.update(personal_overrides)
    return TaxProfile(personal_info=PersonalInfo(**personal))


def test_missing_age_is_unavailable():
    result = assess_tax_profile(_profile(age=0))

    assert result["status"] == "unavailable"
    assert any("age is required" in blocker.lower() for blocker in result["blockers"])


def test_married_status_is_estimate_only_until_spouse_is_modeled():
    result = assess_tax_profile(_profile(filing_status="married_filing_jointly"))

    assert result["status"] == "estimate_only"
    assert any("spouse identity" in warning.lower() for warning in result["warnings"])


def test_age_65_return_is_estimate_only():
    result = assess_tax_profile(_profile(age=65))

    assert result["status"] == "estimate_only"
    assert any("senior deduction" in warning.lower() for warning in result["warnings"])


def test_undetermined_holding_period_is_estimate_only():
    profile = _profile()
    profile.income = Income(capital_gains=[CapitalGain(proceeds=10_000, cost_basis=5_000)])

    result = assess_tax_profile(profile)

    assert result["status"] == "estimate_only"
    assert any("holding period" in warning.lower() for warning in result["warnings"])


def test_fallback_rejects_state_it_cannot_calculate():
    result = assess_tax_profile(_profile(state_of_residence="PA"), engine_mode="fallback")

    assert result["status"] == "unavailable"
    assert any("does not support PA" in blocker for blocker in result["blockers"])


def test_fallback_discloses_schedule_1a_omissions():
    result = assess_tax_profile(_profile(), engine_mode="fallback")

    assert result["status"] == "estimate_only"
    assert any("schedule 1-a" in warning.lower() for warning in result["warnings"])


def test_incompletely_classified_credit_and_itemization_inputs_are_estimates():
    profile = _profile()
    profile.personal_info.dependents = [Dependent(age=10)]
    profile.income.other_income = 500
    profile.itemized_deductions = ItemizedDeductions(state_local_taxes=10_000)

    result = assess_tax_profile(profile)

    assert result["status"] == "estimate_only"
    warnings = " ".join(result["warnings"]).lower()
    assert "dependent-related credits" in warnings
    assert "miscellaneous income" in warnings
    assert "combined state-and-local taxes" in warnings
