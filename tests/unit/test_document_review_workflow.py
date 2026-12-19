"""Regression tests for explicit document review and application staging."""

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai_tax_prep.core.interview_engine import InterviewEngine
from ai_tax_prep.core.tax_profile import TaxProfile
from ai_tax_prep.db.models import Base, Document
from ai_tax_prep.db.repository import SessionRepository
from ai_tax_prep.documents.parser import DocumentParser


def test_interview_upload_stages_extraction_without_changing_profile(tmp_path, monkeypatch):
    document_path = tmp_path / "w2.pdf"
    document_path.write_bytes(b"placeholder")

    class StubParser:
        def __init__(self, session_id, llm):
            pass

        def parse_document(self, path):
            return {
                "doc_type": "w2",
                "extracted_data": {
                    "employer_name": "Example Employer",
                    "wages": 50_000,
                    "federal_withholding": 5_000,
                },
                "confidence": 0.99,
                "needs_review": False,
            }

    monkeypatch.setattr("ai_tax_prep.documents.parser.DocumentParser", StubParser)
    engine = object.__new__(InterviewEngine)
    engine.session_id = "session-id"
    engine.llm = object()
    engine.profile = TaxProfile()

    result = engine.upload_document(str(document_path))

    assert result["success"] is True
    assert result["applied"] is False
    assert result["review_required"] is True
    assert result["needs_review"] is True
    assert engine.profile.income.w2s == []


def test_pending_document_cannot_apply_until_reviewed_and_applies_once():
    db_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(db_engine)
    factory = sessionmaker(bind=db_engine)

    db = factory()
    try:
        session_id = SessionRepository(db).create("document-review", 2025).id
        document = Document(
            session_id=session_id,
            doc_type="w2",
            file_path="w2.pdf",
            original_filename="w2.pdf",
            file_hash="a" * 64,
            tax_year=2025,
            extracted_data=json.dumps(
                {
                    "employer_name": "Example Employer",
                    "wages": 50_000,
                    "federal_withholding": 5_000,
                }
            ),
            confidence_score=0.99,
            needs_review=True,
            review_status="pending",
        )
        db.add(document)
        db.commit()
        document_id = document.id
    finally:
        db.close()

    parser = object.__new__(DocumentParser)
    parser.session_id = session_id
    parser._db_factory = factory
    profile = TaxProfile()

    try:
        with pytest.raises(ValueError, match="Review and accept"):
            parser.apply_reviewed_document(document_id, profile)
        assert profile.income.w2s == []

        reviewed = parser.review_document(document_id, "accept")
        assert reviewed["review_status"] == "accepted"
        assert reviewed["applied"] is False
        assert profile.income.w2s == []

        updated = parser.apply_reviewed_document(document_id, profile)
        assert len(updated.income.w2s) == 1
        assert updated.income.w2s[0].wages == 50_000

        with pytest.raises(ValueError, match="already been applied"):
            parser.apply_reviewed_document(document_id, updated)
        assert len(updated.income.w2s) == 1
    finally:
        db_engine.dispose()
