"""Focused regressions for interview persistence, routing, and input safety."""

import json
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import ai_tax_prep.core.interview_engine as interview_module
from ai_tax_prep.core.interview_engine import (
    InterviewEngine,
    _redact_tax_identifiers,
    _safe_bool,
    _safe_number,
)
from ai_tax_prep.core.interview_steps import get_next_step
from ai_tax_prep.core.tax_profile import TaxProfile
from ai_tax_prep.db.models import Base, ChatMessage
from ai_tax_prep.db.repository import SessionRepository, TaxProfileRepository


def _llm_with_json(extracted_data: dict, display_text: str = "Thanks") -> MagicMock:
    llm = MagicMock()
    llm.chat_json.return_value = {
        "display_text": display_text,
        "extracted_data": extracted_data,
        "needs_clarification": False,
    }
    llm.chat.return_value = display_text
    llm.count_tokens.return_value = 1
    return llm


@pytest.fixture
def interview_store(monkeypatch):
    db_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(db_engine)
    factory = sessionmaker(bind=db_engine)

    db = factory()
    try:
        session_id = SessionRepository(db).create("interview-regression", 2025).id
    finally:
        db.close()

    monkeypatch.setattr(interview_module, "init_db", lambda: None)
    monkeypatch.setattr(interview_module, "get_session_factory", lambda: factory)

    yield factory, session_id
    db_engine.dispose()


def _engine(session_id: str, llm: MagicMock) -> InterviewEngine:
    engine = InterviewEngine(session_id, llm_client=llm)
    engine._get_document_summary = lambda: "No documents uploaded yet."
    return engine


def _set_step(factory, session_id: str, step_id: str) -> None:
    db = factory()
    try:
        SessionRepository(db).update_step(session_id, step_id)
    finally:
        db.close()


def test_welcome_filing_status_is_normalized_saved_and_restored(interview_store):
    factory, session_id = interview_store
    engine = _engine(
        session_id,
        _llm_with_json({"filing_status": "Married Filing Jointly"}),
    )

    result = engine.process_user_input("Married filing jointly")

    assert result["action"] == "next"
    assert result["next_step"] == "personal_info"
    assert engine.profile.personal_info.filing_status == "married_filing_jointly"

    db = factory()
    try:
        stored = TaxProfileRepository(db).get_by_session(session_id)
        assert stored.filing_status == "married_filing_jointly"
        assert json.loads(stored.profile_data)["personal_info"]["filing_status"] == ("married_filing_jointly")
    finally:
        db.close()

    restored = _engine(session_id, _llm_with_json({}))
    assert restored.current_step_id == "personal_info"
    assert restored.profile.personal_info.filing_status == "married_filing_jointly"


def test_invalid_welcome_status_does_not_advance_or_persist(interview_store):
    factory, session_id = interview_store
    engine = _engine(session_id, _llm_with_json({"filing_status": "divorced"}))

    result = engine.process_user_input("Divorced")

    assert result["action"] == "continue"
    assert result["next_step"] is None
    assert engine.current_step_id == "welcome"
    assert engine.profile.personal_info.filing_status == ""

    db = factory()
    try:
        stored = TaxProfileRepository(db).get_by_session(session_id)
        assert stored.filing_status in (None, "")
        assert stored.profile_data == "{}"
    finally:
        db.close()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (True, True),
        (False, False),
        (" yes ", True),
        ("false", False),
        (1, True),
        (0, False),
        ("maybe", None),
        (2, None),
        (None, None),
    ],
)
def test_interview_boolean_parser_is_explicit(raw, expected):
    assert _safe_bool(raw) is expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("$1,234.56", 1234.56),
        ("(250.00)", -250.0),
        (0, 0.0),
        (True, None),
        ("NaN", None),
        (float("inf"), None),
        ("not a number", None),
        (None, None),
    ],
)
def test_interview_number_parser_accepts_only_finite_explicit_numbers(raw, expected):
    assert _safe_number(raw) == expected


def test_extracted_record_parsing_is_atomic_and_false_string_stays_false():
    engine = object.__new__(InterviewEngine)
    engine.profile = TaxProfile()
    engine._pending_income_types = set()

    assert engine._apply_extracted_data(
        "interest_income",
        {
            "payer_name": "Example Bank",
            "amount": "$1,234.56",
            "is_tax_exempt": "false",
        },
    )
    interest = engine.profile.income.interest[0]
    assert interest.amount == 1234.56
    assert interest.is_tax_exempt is False

    before = engine.profile.to_json()
    assert not engine._apply_extracted_data(
        "w2_income",
        {
            "employer_name": "Example Employer",
            "wages": 50_000,
            "federal_withholding": "not a number",
        },
    )
    assert engine.profile.to_json() == before
    assert engine.profile.income.w2s == []


def test_selected_income_types_survive_resume_and_drive_later_routes(interview_store):
    factory, session_id = interview_store
    _set_step(factory, session_id, "income_sources")
    engine = _engine(
        session_id,
        _llm_with_json({"income_types": ["W-2 wages", "interest", "rental"]}),
    )

    first = engine.process_user_input("W-2, interest, and rental income")

    assert first["next_step"] == "w2_income"
    assert engine.profile.interview_state.selected_income_types == [
        "w2",
        "interest",
        "rental",
    ]

    _set_step(factory, session_id, "w2_more")
    resumed = _engine(session_id, _llm_with_json({"has_more_w2": "false"}))
    assert resumed.profile.interview_state.selected_income_types == [
        "w2",
        "interest",
        "rental",
    ]

    after_w2 = resumed.process_user_input("No")

    assert after_w2["next_step"] == "interest_income"
    assert get_next_step("interest_income", resumed.profile) == "rental_income"


def test_income_gaps_no_advances_without_erasing_existing_income(interview_store):
    factory, session_id = interview_store
    _set_step(factory, session_id, "income_gaps")
    engine = _engine(
        session_id,
        _llm_with_json({"has_additional_income": "no", "income_types": []}),
    )
    engine.profile.income.other_income = 75
    engine._save_profile()

    result = engine.process_user_input("No additional income")

    assert result["next_step"] == "adjustments"
    assert engine.profile.income.other_income == 75
    assert engine.profile.interview_state.selected_income_types == []


def test_income_gaps_types_are_persisted_and_route_to_first_detail(interview_store):
    factory, session_id = interview_store
    _set_step(factory, session_id, "income_gaps")
    engine = _engine(
        session_id,
        _llm_with_json(
            {
                "has_additional_income": True,
                "income_types": ["freelance", "rental income"],
            }
        ),
    )

    result = engine.process_user_input("Freelance and rental income")

    assert result["next_step"] == "self_employment_income"
    restored = _engine(session_id, _llm_with_json({}))
    assert restored.profile.interview_state.selected_income_types == [
        "self_employment",
        "rental",
    ]
    assert get_next_step("self_employment_income", restored.profile) == "rental_income"


def test_ssn_and_ein_are_redacted_before_storage_and_model_context(interview_store):
    factory, session_id = interview_store
    llm = _llm_with_json({})
    engine = _engine(session_id, llm)

    engine._save_message(
        "user",
        "My SSN is 123-45-6789 and the employer EIN is 12-3456789.",
    )
    db = factory()
    try:
        stored = db.query(ChatMessage).order_by(ChatMessage.id.desc()).first()
        assert "123-45-6789" not in stored.content
        assert "12-3456789" not in stored.content
        assert stored.content.count("[REDACTED TAX ID]") == 2

        db.add(
            ChatMessage(
                session_id=session_id,
                role="user",
                content="Legacy raw SSN 987-65-4321",
                step_id="welcome",
            )
        )
        db.commit()
    finally:
        db.close()

    history = engine._get_chat_history()
    assert "987-65-4321" not in str(history)
    assert "[REDACTED TAX ID]" in str(history)


def test_redaction_does_not_remove_tax_years_or_currency():
    text = "Tax year 2025, wages $123,456.78, SSN 123456789"
    redacted = _redact_tax_identifiers(text)

    assert "2025" in redacted
    assert "$123,456.78" in redacted
    assert "123456789" not in redacted
