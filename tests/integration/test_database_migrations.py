"""Fresh-install database migration smoke test."""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text


def test_fresh_database_is_migrated_and_private(tmp_path, monkeypatch):
    from ai_tax_prep.db import database

    db_path = tmp_path / "private" / "taxsight.db"
    monkeypatch.setenv("TAX_PREP_DB_PATH", str(db_path))
    database._engine = None
    database._SessionLocal = None

    try:
        database.init_db()
        inspector = inspect(database.get_engine())

        assert "alembic_version" in inspector.get_table_names()
        document_columns = {column["name"] for column in inspector.get_columns("documents")}
        assert {"file_hash", "review_status", "applied_at"} <= document_columns
        calculation_columns = {column["name"] for column in inspector.get_columns("calculation_results")}
        assert {"calculation_status", "input_hash", "schema_version"} <= calculation_columns
        if os.name == "posix":
            assert db_path.stat().st_mode & 0o777 == 0o600
    finally:
        if database._engine is not None:
            database._engine.dispose()
        database._engine = None
        database._SessionLocal = None


def test_legacy_duplicate_session_names_are_preserved_and_disambiguated(tmp_path, monkeypatch):
    from ai_tax_prep.db import database

    db_path = tmp_path / "legacy.db"
    monkeypatch.setenv("TAX_PREP_DB_PATH", str(db_path))
    database._engine = None
    database._SessionLocal = None

    try:
        engine = database.get_engine()
        config = Config()
        config.set_main_option("script_location", str(Path(database.__file__).with_name("alembic")))
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0001_initial")
            connection.execute(
                text(
                    """
                    INSERT INTO sessions
                        (id, name, tax_year, status, current_step, created_at, updated_at)
                    VALUES
                        ('one', 'My return', 2025, 'in_progress', NULL, '2025-01-01', '2025-01-01'),
                        ('two', 'My return', 2025, 'in_progress', NULL, '2025-01-02', '2025-01-02'),
                        ('three', 'My return (2)', 2025, 'in_progress', NULL, '2025-01-03', '2025-01-03')
                    """
                )
            )
            connection.execute(
                text(
                    """
                    INSERT INTO tax_profiles
                        (id, session_id, filing_status, state_of_residence,
                         num_dependents, profile_data, updated_at)
                    VALUES
                        ('profile-two', 'two', 'single', 'NY', 0, '{}', '2025-01-02')
                    """
                )
            )

            # Reproduce an interrupted legacy stamp: the version table exists,
            # but its row was rolled back while the original schema and data
            # remained intact.
            connection.execute(text("DELETE FROM alembic_version"))

        database.init_db()

        with database.get_engine().connect() as connection:
            names = connection.execute(text("SELECT name FROM sessions ORDER BY created_at, id")).scalars().all()
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            profile_session = connection.execute(
                text("SELECT session_id FROM tax_profiles WHERE id = 'profile-two'")
            ).scalar_one()

        assert names == ["My return", "My return (3)", "My return (2)"]
        assert len(names) == len(set(names))
        assert revision == "0002_review_and_provenance"
        assert profile_session == "two"
    finally:
        if database._engine is not None:
            database._engine.dispose()
        database._engine = None
        database._SessionLocal = None


def test_concurrent_initialization_runs_one_safe_upgrade(tmp_path, monkeypatch):
    from ai_tax_prep.db import database

    db_path = tmp_path / "concurrent.db"
    monkeypatch.setenv("TAX_PREP_DB_PATH", str(db_path))
    database._engine = None
    database._SessionLocal = None

    try:
        with ThreadPoolExecutor(max_workers=6) as executor:
            futures = [executor.submit(database.init_db) for _ in range(6)]
            for future in futures:
                future.result()

        with database.get_engine().connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert revision == "0002_review_and_provenance"
    finally:
        if database._engine is not None:
            database._engine.dispose()
        database._engine = None
        database._SessionLocal = None
