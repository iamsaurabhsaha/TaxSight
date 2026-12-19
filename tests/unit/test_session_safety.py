"""Regression tests for tax-year and persisted-profile fail-closed behavior."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import ai_tax_prep.core.session as session_module
from ai_tax_prep.core.session import CorruptTaxProfileError, SessionManager
from ai_tax_prep.db.models import Base
from ai_tax_prep.db.repository import SessionRepository, TaxProfileRepository


def test_create_session_rejects_unsupported_tax_year_before_database_access(monkeypatch):
    monkeypatch.setattr(
        session_module,
        "get_settings",
        lambda: SimpleNamespace(supported_tax_years=(2025,)),
    )
    manager = object.__new__(SessionManager)
    manager._get_db = MagicMock(side_effect=AssertionError("database should not be opened"))

    with pytest.raises(ValueError, match="Tax year 2024 is not supported"):
        manager.create_session("unsupported", tax_year=2024)

    manager._get_db.assert_not_called()


def test_corrupt_profile_json_raises_without_resetting_saved_data():
    db_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(db_engine)
    factory = sessionmaker(bind=db_engine)
    corrupt_json = '{"personal_info":'

    db = factory()
    try:
        session_id = SessionRepository(db).create("corrupt-profile", 2025).id
        stored = TaxProfileRepository(db).get_by_session(session_id)
        stored.profile_data = corrupt_json
        db.commit()
    finally:
        db.close()

    manager = object.__new__(SessionManager)
    manager._factory = factory

    try:
        with pytest.raises(CorruptTaxProfileError, match="was not reset"):
            manager.get_tax_profile(session_id)

        db = factory()
        try:
            stored = TaxProfileRepository(db).get_by_session(session_id)
            assert stored.profile_data == corrupt_json
        finally:
            db.close()
    finally:
        db_engine.dispose()
