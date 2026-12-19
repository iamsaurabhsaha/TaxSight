"""Add document review and calculation provenance fields.

Revision ID: 0002_review_and_provenance
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_review_and_provenance"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("original_filename", sa.String(), nullable=True))
        batch.add_column(sa.Column("file_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("tax_year", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("classification_confidence", sa.Float(), nullable=True))
        batch.add_column(sa.Column("review_status", sa.String(), nullable=False, server_default="pending"))
        batch.add_column(sa.Column("extraction_error", sa.Text(), nullable=True))
        batch.add_column(sa.Column("reviewed_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("applied_at", sa.DateTime(), nullable=True))
        batch.create_unique_constraint("uq_document_session_hash", ["session_id", "file_hash"])

    # Pre-migration versions allowed duplicate display names. Preserve every
    # return while making names deterministic before adding the constraint.
    connection = op.get_bind()
    session_rows = list(connection.execute(sa.text("SELECT id, name FROM sessions ORDER BY created_at, id")).mappings())
    taken_names = {str(row["name"]) for row in session_rows}
    seen_names: set[str] = set()
    for row in session_rows:
        name = str(row["name"])
        if name not in seen_names:
            seen_names.add(name)
            continue

        suffix = 2
        candidate = f"{name} ({suffix})"
        while candidate in taken_names:
            suffix += 1
            candidate = f"{name} ({suffix})"
        connection.execute(
            sa.text("UPDATE sessions SET name = :name WHERE id = :session_id"),
            {"name": candidate, "session_id": row["id"]},
        )
        taken_names.add(candidate)
        seen_names.add(candidate)

    # A unique index enforces the same invariant without rebuilding the parent
    # table. Rebuilding `sessions` fails on SQLite when existing child rows are
    # protected by foreign-key enforcement.
    op.create_index("uq_sessions_name", "sessions", ["name"], unique=True)

    with op.batch_alter_table("calculation_results") as batch:
        batch.add_column(
            sa.Column(
                "calculation_status",
                sa.String(),
                nullable=False,
                server_default="estimate",
            )
        )
        batch.add_column(sa.Column("app_version", sa.String(), nullable=True))
        batch.add_column(sa.Column("policy_version", sa.String(), nullable=True))
        batch.add_column(sa.Column("schema_version", sa.String(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("input_hash", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("calculation_results") as batch:
        batch.drop_column("input_hash")
        batch.drop_column("schema_version")
        batch.drop_column("policy_version")
        batch.drop_column("app_version")
        batch.drop_column("calculation_status")
    op.drop_index("uq_sessions_name", table_name="sessions")
    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint("uq_document_session_hash", type_="unique")
        batch.drop_column("applied_at")
        batch.drop_column("reviewed_at")
        batch.drop_column("extraction_error")
        batch.drop_column("review_status")
        batch.drop_column("classification_confidence")
        batch.drop_column("tax_year")
        batch.drop_column("file_hash")
        batch.drop_column("original_filename")
