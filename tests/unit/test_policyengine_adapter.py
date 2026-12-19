"""Tests for safe TaxProfile-to-PolicyEngine translation."""

import pytest

from ai_tax_prep.core.tax_profile import (
    Adjustments,
    Income,
    ItemizedDeductions,
    PersonalInfo,
    TaxProfile,
)
from ai_tax_prep.tax.policyengine_adapter import build_household


def _profile(**kwargs) -> TaxProfile:
    return TaxProfile(
        personal_info=PersonalInfo(
            age=40,
            filing_status="single",
            state_of_residence="CA",
        ),
        **kwargs,
    )


def test_build_household_rejects_missing_age_instead_of_inventing_one():
    profile = _profile()
    profile.personal_info.age = 0

    with pytest.raises(ValueError, match="age is required"):
        build_household(profile)


def test_build_household_maps_other_income_adjustments_and_itemization():
    profile = _profile(
        income=Income(other_income=1_250),
        adjustments=Adjustments(
            hsa_contributions=2_000,
            student_loan_interest=1_500,
            educator_expenses=300,
        ),
        itemized_deductions=ItemizedDeductions(
            state_local_taxes=12_000,
            mortgage_interest=8_000,
            charitable_cash=500,
        ),
        use_itemized=True,
    )

    household = build_household(profile)
    filer = household["people"]["filer"]
    tax_unit = household["tax_units"]["tax_unit"]

    assert filer["age"]["2025"] == 40
    assert filer["miscellaneous_income"]["2025"] == 1_250
    assert filer["student_loan_interest"]["2025"] == 1_500
    assert filer["educator_expense"]["2025"] == 300
    assert filer["home_mortgage_interest"]["2025"] == 8_000
    assert tax_unit["health_savings_account_ald"]["2025"] == 2_000
    assert tax_unit["state_withheld_income_tax"]["2025"] == 12_000
    assert tax_unit["tax_unit_itemizes"]["2025"] is True


def test_unclassified_itemized_deduction_fails_closed():
    profile = _profile(itemized_deductions=ItemizedDeductions(other_deductions=1_000))

    with pytest.raises(ValueError, match="cannot be mapped safely"):
        build_household(profile)
