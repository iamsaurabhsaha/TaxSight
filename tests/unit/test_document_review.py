"""Regression tests for document extraction and mapping safety."""

import math

import pytest

from ai_tax_prep.core.tax_profile import TaxProfile
from ai_tax_prep.documents.parser import DocumentParser, _safe_bool, _safe_float
from ai_tax_prep.documents.schemas import W2Data
from ai_tax_prep.documents.vision import _validate_extraction


def _parser_without_services() -> DocumentParser:
    return object.__new__(DocumentParser)


def test_empty_schema_defaults_never_receive_high_confidence():
    result = _validate_extraction({}, W2Data, base_confidence=0.62)

    assert result["extracted_data"] == {}
    assert result["confidence"] == 0
    assert "no usable" in result["error"].lower()


def test_unknown_or_nonfinite_model_values_fail_validation():
    unknown = _validate_extraction(
        {"employer_name": "Example", "invented_box": 100},
        W2Data,
        base_confidence=0.62,
    )
    nonfinite = _validate_extraction(
        {"employer_name": "Example", "wages": math.nan},
        W2Data,
        base_confidence=0.62,
    )

    assert unknown["extracted_data"] == {}
    assert nonfinite["extracted_data"] == {}
    assert unknown["confidence"] < 0.85
    assert nonfinite["confidence"] < 0.85


def test_document_boolean_parser_does_not_treat_false_string_as_true():
    assert _safe_bool("false") is False
    assert _safe_bool("no") is False
    assert _safe_bool("true") is True
    with pytest.raises(ValueError):
        _safe_bool("maybe")


def test_document_amount_parser_rejects_negative_and_nonfinite_values():
    assert _safe_float("$1,234.56") == 1234.56
    with pytest.raises(ValueError):
        _safe_float(-1)
    with pytest.raises(ValueError):
        _safe_float(float("nan"))


def test_1099_int_keeps_taxable_and_tax_exempt_interest_separate():
    profile = TaxProfile()
    parser = _parser_without_services()

    parser.apply_to_profile(
        {
            "payer_name": "Example Bank",
            "interest_income": 100,
            "tax_exempt_interest": 25,
            "federal_withholding": 5,
        },
        "1099_int",
        profile,
    )

    assert profile.income.total_interest() == 100
    assert sum(item.amount for item in profile.income.interest if item.is_tax_exempt) == 25
    other_withholding = getattr(
        profile.payments,
        "other_federal_withholding",
        profile.payments.federal_withholding,
    )
    assert other_withholding == 5


def test_consolidated_1099_preserves_holding_periods_and_other_income():
    profile = TaxProfile()
    parser = _parser_without_services()

    parser.apply_to_profile(
        {
            "payer_name": "Example Brokerage",
            "short_term_proceeds": 150,
            "short_term_cost_basis": 100,
            "long_term_proceeds": 500,
            "long_term_cost_basis": 300,
            "other_income": 40,
        },
        "consolidated_1099",
        profile,
    )

    assert [gain.is_long_term for gain in profile.income.capital_gains] == [False, True]
    assert profile.income.total_capital_gains() == 250
    assert profile.income.other_income == 40
