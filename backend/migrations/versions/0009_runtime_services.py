"""Operational service leases, no tenant model/result data or broad runtime grants."""

import sqlalchemy as sa
from alembic import op

revision = "0009_runtime_services"
down_revision = "0008_query_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "runtime_services",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("component", sa.String(16), nullable=False),
        sa.Column("store_id", sa.String(80), nullable=False),
        sa.Column("registry_hash", sa.String(71), nullable=False),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("component IN ('worker','scheduler')", name="component"),
        sa.CheckConstraint("expires_at > heartbeat_at", name="expiry"),
        schema="fea",
    )
    op.execute("ALTER TABLE fea.runtime_services ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE fea.runtime_services FORCE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON fea.runtime_services FROM PUBLIC")
    # Explicitly granted API roles can observe only operational non-tenant metadata.
    op.execute("CREATE POLICY service_read ON fea.runtime_services FOR SELECT USING (true)")
    for action, clause in (
        ("INSERT", "WITH CHECK (fea.is_queue_worker())"),
        ("UPDATE", "USING (fea.is_queue_worker()) WITH CHECK (fea.is_queue_worker())"),
        ("DELETE", "USING (fea.is_queue_worker())"),
    ):
        op.execute(
            f"CREATE POLICY service_{action.lower()} ON fea.runtime_services FOR {action} {clause}"
        )


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: restore a verified backup or repair forward")
