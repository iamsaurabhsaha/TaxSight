"""Correctness, fail-closed, and provenance tests for TaxEngine."""

import hashlib
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai_tax_prep.core.tax_profile import (
    Dependent,
    Income,
    ItemizedDeductions,
    Payments,
    PersonalInfo,
    TaxProfile,
    W2Income,
)
from ai_tax_prep.db.models import Base, CalculationResult
from ai_tax_prep.tax.engine import TaxCalculationUnavailableError, TaxEngine


def _profile(
    *,
    wages: float = 50_000,
    other_income: float = 0,
    state: str = "FL",
    filing_status: str = "single",
    age: int = 40,
) -> TaxProfile:
    return TaxProfile(
        personal_info=PersonalInfo(
            age=age,
            filing_status=filing_status,
            state_of_residence=state,
        ),
        income=Income(
            w2s=[W2Income(wages=wages)] if wages else [],
            other_income=other_income,
        ),
        payments=Payments(),
    )


def _engine(mode: str = "disabled", consent: bool = False) -> TaxEngine:
    engine = TaxEngine.__new__(TaxEngine)
    engine.session_id = "test-session"
    engine.settings = SimpleNamespace(
        pe_mode=mode,
        allow_external_services=consent,
    )
    engine.llm = None
    return engine


def _successful_pe_result(*, itemizes: bool = False) -> dict:
    return {
        "engine": "policyengine_local",
        "success": True,
        "federal_income_tax": 4_000,
        "income_tax_before_credits": 4_500,
        "taxable_income": 34_250,
        "agi": 50_000,
        "standard_deduction": 15_750,
        "itemizes": itemizes,
        "itemized_deduction": 20_000 if itemizes else 0,
        "eitc": 0,
        "child_tax_credit": 500,
        "self_employment_tax": 0,
        "state_income_tax": 0,
    }


def test_api_mode_without_consent_never_calls_remote_and_falls_back(monkeypatch):
    engine = _engine(mode="api", consent=False)

    def fail_if_called(_profile):
        raise AssertionError("external API must not be called")

    monkeypatch.setattr("ai_tax_prep.tax.engine.calculate_via_api", fail_if_called)
    result = engine.calculate(_profile(), persist=False)

    assert result["calculation_status"] == "limited_estimate"
    assert result["primary_engine"] == "policyengine_api"
    assert any("explicit external-service consent" in warning for warning in result["warnings"])


def test_missing_age_fails_before_any_engine_call(monkeypatch):
    engine = _engine(mode="local")

    def fail_if_called(_profile):
        raise AssertionError("primary engine must not be called")

    monkeypatch.setattr("ai_tax_prep.tax.engine.calculate_local", fail_if_called)

    with pytest.raises(TaxCalculationUnavailableError, match="age is required"):
        engine.calculate(_profile(age=0), persist=False)


def test_successful_policyengine_result_reports_actual_deduction(monkeypatch):
    engine = _engine(mode="local")
    monkeypatch.setattr(
        "ai_tax_prep.tax.engine.calculate_local",
        lambda _profile: _successful_pe_result(itemizes=True),
    )

    result = engine.calculate(_profile(), persist=False)

    assert result["deduction_used"] == 20_000
    assert result["itemized_total"] == 20_000


def test_married_result_is_not_labeled_fully_supported(monkeypatch):
    engine = _engine(mode="local")
    monkeypatch.setattr(
        "ai_tax_prep.tax.engine.calculate_local",
        lambda _profile: _successful_pe_result(),
    )

    result = engine.calculate(_profile(filing_status="married_filing_jointly"), persist=False)

    assert result["calculation_status"] == "estimate_only"
    assert any("spouse identity" in warning.lower() for warning in result["warnings"])


def test_fallback_includes_other_income_applies_ctc_and_discloses_omissions():
    engine = _engine()
    profile = _profile(wages=50_000, other_income=10_000)
    profile.personal_info.dependents = [Dependent(age=10, months_lived_with_you=12)]

    result = engine.calculate(profile, persist=False)

    assert result["agi"] == pytest.approx(60_000)
    assert result["child_tax_credit"] > 0
    assert result["federal_income_tax"] < result["income_tax_before_credits"]
    assert any("schedule 1-a" in warning.lower() for warning in result["warnings"])


@pytest.mark.parametrize(
    ("income", "expected_salt"),
    [(100_000, 20_000), (300_000, 5_000)],
)
def test_mfs_fallback_uses_2025_half_salt_caps(income, expected_salt):
    engine = _engine()
    profile = _profile(
        wages=income,
        filing_status="married_filing_separately",
    )
    profile.itemized_deductions = ItemizedDeductions(state_local_taxes=50_000)
    profile.use_itemized = True

    result = engine.calculate(profile, persist=False)

    assert result["itemized_total"] == pytest.approx(expected_salt)


def test_mfs_ordinary_income_switches_to_37_percent_after_375800():
    engine = _engine()

    tax_at_threshold = engine._rough_federal_tax(375_800, "married_filing_separately")
    tax_above_threshold = engine._rough_federal_tax(400_000, "married_filing_separately")

    assert tax_above_threshold - tax_at_threshold == pytest.approx(24_200 * 0.37)


def test_qualifying_surviving_spouse_uses_joint_ordinary_brackets():
    engine = _engine()

    assert engine._rough_federal_tax(250_000, "qualifying_surviving_spouse") == engine._rough_federal_tax(
        250_000, "married_filing_jointly"
    )


@pytest.mark.parametrize(
    ("status", "zero_limit", "twenty_limit"),
    [
        ("single", 48_350, 533_400),
        ("married_filing_jointly", 96_700, 600_050),
        ("married_filing_separately", 48_350, 300_000),
        ("head_of_household", 64_750, 566_700),
        ("qualifying_surviving_spouse", 96_700, 600_050),
    ],
)
def test_preferential_income_thresholds_by_filing_status(status, zero_limit, twenty_limit):
    engine = _engine()

    assert engine._qualified_dividend_tax(1, zero_limit - 1, status) == 0
    assert engine._qualified_dividend_tax(1, zero_limit, status) == pytest.approx(0.15)
    assert engine._qualified_dividend_tax(1, twenty_limit, status) == pytest.approx(0.20)


def test_unsupported_fallback_state_is_unavailable():
    with pytest.raises(TaxCalculationUnavailableError, match="does not support PA"):
        _engine().calculate(_profile(state="PA"), persist=False)


def test_what_if_is_typed_does_not_persist_or_mutate_original(monkeypatch):
    engine = _engine()
    profile = _profile()
    save_calls = []
    monkeypatch.setattr(engine, "_save_result", lambda *_args: save_calls.append(True))

    result = engine.what_if(profile, {"additional_income": 1_000})

    assert result["scenario"]["agi"] == pytest.approx(result["baseline"]["agi"] + 1_000)
    assert profile.income.other_income == 0
    assert save_calls == []

    with pytest.raises(ValidationError):
        engine.what_if(profile, {"typo_income": 1_000})


def test_result_has_hash_and_persisted_provenance():
    sql_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(sql_engine)
    factory = sessionmaker(bind=sql_engine)
    engine = _engine()
    engine._db_factory = factory
    profile = _profile()

    result = engine.calculate(profile)

    expected_hash = hashlib.sha256(profile.to_json().encode("utf-8")).hexdigest()
    assert result["input_hash"] == expected_hash
    assert result["calculation_status"] == "limited_estimate"
    assert result["app_version"]
    assert result["policy_version"] == "taxsight-fallback:2025-v1"
    assert result["schema_version"] == "1"

    with factory() as db:
        saved = db.query(CalculationResult).one()
        assert saved.input_hash == expected_hash
        assert saved.calculation_status == result["calculation_status"]
        assert saved.app_version == result["app_version"]
        assert saved.policy_version == result["policy_version"]
        assert saved.schema_version == "1"


@pytest.mark.parametrize(
    ("balance", "expected", "forbidden"),
    [(500, "refund", "amount owed"), (-500, "amount owed", "refund")],
)
def test_explanation_cannot_reverse_refund_sign(balance, expected, forbidden):
    explanation = (
        _engine()
        .explain_results(
            {
                "tax_year": 2025,
                "filing_status": "single",
                "agi": 50_000,
                "taxable_income": 34_250,
                "itemizes": False,
                "federal_income_tax": 4_000,
                "state_income_tax": 0,
                "total_refund_or_owed": balance,
                "effective_total_rate": 8,
                "calculation_status": "supported",
            }
        )
        .lower()
    )

    assert expected in explanation
    assert forbidden not in explanation
