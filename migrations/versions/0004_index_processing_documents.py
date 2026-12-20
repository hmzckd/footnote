"""index processing documents"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_documents_processing",
        "documents",
        ["locked_until"],
        postgresql_where="status = 'processing'",
    )


def downgrade() -> None:
    op.drop_index("ix_documents_processing", table_name="documents")
