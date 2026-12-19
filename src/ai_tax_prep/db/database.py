"""Database engine, migrations, and session lifecycle."""

import os
import threading
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import sessionmaker

from ai_tax_prep.config.settings import get_settings, restrict_permissions


class DatabaseStateError(RuntimeError):
    """The local database exists but is not in a state TaxSight can safely open."""


_engine = None
_SessionLocal = None
_init_lock = threading.Lock()
_initialized_engine = None

_BASE_TABLES = {
    "sessions",
    "tax_profiles",
    "documents",
    "chat_messages",
    "chat_summaries",
    "calculation_results",
}
_REVIEW_COLUMNS = {
    "original_filename",
    "file_hash",
    "tax_year",
    "classification_confidence",
    "review_status",
    "extraction_error",
    "reviewed_at",
    "applied_at",
}
_PROVENANCE_COLUMNS = {
    "calculation_status",
    "app_version",
    "policy_version",
    "schema_version",
    "input_hash",
}


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        settings.ensure_app_dir()
        _engine = create_engine(
            f"sqlite:///{settings.db_path}",
            echo=False,
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(_engine, "connect")
        def _enable_sqlite_safety(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return _engine


def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine())
    return _SessionLocal


def init_db() -> None:
    """Bring a fresh or existing TaxSight database to the current schema."""
    global _initialized_engine

    # The web UI can issue several requests as soon as it opens. Only one of
    # them may inspect or upgrade the database; the rest wait for completion.
    with _init_lock:
        engine = get_engine()
        if _initialized_engine is engine:
            return

        migrations_path = Path(__file__).with_name("alembic")
        config = Config()
        config.set_main_option("script_location", str(migrations_path))

        # Commit legacy stamping separately from the upgrade. If an upgrade is
        # interrupted, a retry must resume at 0002 instead of trying to create
        # the already-existing 0001 tables again.
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            inspector = inspect(connection)
            tables = set(inspector.get_table_names())
            revision = (
                MigrationContext.configure(connection).get_current_revision() if "alembic_version" in tables else None
            )

            if "sessions" in tables and revision is None:
                missing_tables = _BASE_TABLES - tables
                if missing_tables:
                    missing = ", ".join(sorted(missing_tables))
                    raise DatabaseStateError(
                        "TaxSight found an incomplete legacy database; "
                        f"missing tables: {missing}. Restore a backup before retrying."
                    )

                document_columns = {column["name"] for column in inspector.get_columns("documents")}
                result_columns = {column["name"] for column in inspector.get_columns("calculation_results")}
                session_indexes = {index["name"] for index in inspector.get_indexes("sessions")}
                has_review_schema = _REVIEW_COLUMNS <= document_columns
                has_provenance_schema = _PROVENANCE_COLUMNS <= result_columns
                has_unique_names = "uq_sessions_name" in session_indexes
                has_any_upgrade_marker = bool(
                    (_REVIEW_COLUMNS & document_columns) or (_PROVENANCE_COLUMNS & result_columns) or has_unique_names
                )

                if has_review_schema and has_provenance_schema and has_unique_names:
                    inferred_revision = "0002_review_and_provenance"
                elif not has_any_upgrade_marker:
                    inferred_revision = "0001_initial"
                else:
                    raise DatabaseStateError(
                        "TaxSight found a partially upgraded database. Your data was not changed; "
                        "restore the pre-upgrade backup or contact support before retrying."
                    )
                command.stamp(config, inferred_revision)

        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")

        settings = get_settings()
        if os.name == "posix" and settings.db_path.exists():
            restrict_permissions(settings.db_path, 0o600)
        _initialized_engine = engine


def get_db():
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()
