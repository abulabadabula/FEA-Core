"""Bounded project job-history pagination. No data or roles are rewritten."""

from alembic import op

revision = "0008_query_indexes"
down_revision = "0007_atomic_results"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_jobs_history",
        "analysis_jobs",
        ["tenant_id", "project_id", "created_at", "id"],
        schema="fea",
    )


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: use a verified backup or a repair migration")
