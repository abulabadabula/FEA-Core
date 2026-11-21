"""Publication evidence, recoverable drafts and logical deletion. Frozen additive DDL."""

import sqlalchemy as sa
from alembic import op

revision = "0004_revision_publication"
down_revision = "0003_identity_authorization"
branch_labels = None
depends_on = None


def upgrade() -> None:
    statements = [
        "ALTER TABLE fea.projects ADD COLUMN deleted_at timestamptz",
        "ALTER TABLE fea.models ADD COLUMN deleted_at timestamptz",
        "ALTER TABLE fea.model_drafts ADD COLUMN source_profile varchar(100), "
        "ADD COLUMN source_bytes bytea, ADD COLUMN base_revision_id uuid",
        "ALTER TABLE fea.model_drafts ADD CONSTRAINT fk_drafts_base_revision "
        "FOREIGN KEY(tenant_id,project_id,model_id,base_revision_id) "
        "REFERENCES fea.model_revisions(tenant_id,project_id,model_id,id)",
        "ALTER TABLE fea.model_drafts ADD CONSTRAINT ck_model_drafts_source_bytes "
        "CHECK(source_bytes IS NULL OR convert_from(source_bytes,'UTF8')::jsonb=source_json)",
        "ALTER TABLE fea.model_revisions ADD COLUMN publication_metadata jsonb "
        "NOT NULL DEFAULT '{}'::jsonb",
        "ALTER TABLE fea.model_revisions ADD CONSTRAINT ck_model_revisions_publication_object "
        "CHECK(jsonb_typeof(publication_metadata)='object')",
        "CREATE INDEX ix_revisions_model_history ON fea.model_revisions "
        "(tenant_id,project_id,model_id,created_at,id)",
        "DROP POLICY scope_access ON fea.project_memberships",
        """CREATE POLICY scope_access ON fea.project_memberships
        USING(user_id=fea.context_principal()
          AND (fea.context_tenant() IS NULL OR tenant_id=fea.context_tenant())
          AND (project_id=fea.context_project() OR
            (fea.context_project() IS NULL AND tenant_id=fea.context_tenant())))
        WITH CHECK(user_id=fea.context_principal() AND project_id=fea.context_project()
                   AND tenant_id=fea.context_tenant())""",
        """CREATE FUNCTION fea.can_discover_project(t uuid,p uuid) RETURNS boolean
        LANGUAGE sql STABLE AS $$ SELECT fea.context_project() IS NULL
        AND t=fea.context_tenant() AND fea.identity_alive() AND EXISTS(
          SELECT 1 FROM fea.memberships m LEFT JOIN fea.project_memberships pm
          ON pm.tenant_id=m.tenant_id AND pm.user_id=m.user_id AND pm.project_id=p AND pm.active
          WHERE m.tenant_id=t AND m.user_id=fea.context_principal() AND m.active
          AND ((fea.credential_allows(t,p,'model:read') AND fea.role_allows(m.role,'model:read')
            AND (m.role IN ('owner','admin') OR fea.role_allows(pm.role,'model:read')))
            OR (fea.credential_allows(t,p,'project:manage')
                AND m.role IN ('owner','admin')))) $$""",
        "DROP POLICY scoped_read ON fea.projects",
        """CREATE POLICY scoped_read ON fea.projects FOR SELECT USING(
        (deleted_at IS NULL OR fea.can_project(tenant_id,id,'project:manage')) AND
        (fea.can_discover_project(tenant_id,id) OR EXISTS(SELECT 1 FROM
        unnest(ARRAY['model:read','model:write','analysis:submit','analysis:cancel',
        'analysis:cancel:any','results:read','results:export','proposal:apply',
        'optimization:run','project:manage']) a WHERE fea.can_project(tenant_id,id,a))))""",
        "CREATE POLICY model_live ON fea.models AS RESTRICTIVE FOR SELECT "
        "USING(deleted_at IS NULL OR fea.can_project(tenant_id,project_id,'model:write'))",
    ]
    # Restrictive policies supplement (never replace) M05 action/credential policies.
    for table in ("models", "model_branches", "model_drafts", "model_revisions"):
        parent = (
            f"EXISTS(SELECT 1 FROM fea.projects p WHERE p.id={table}.project_id "
            f"AND p.tenant_id={table}.tenant_id AND p.deleted_at IS NULL)"
        )
        if table != "models":
            parent += (
                f" AND EXISTS(SELECT 1 FROM fea.models m WHERE m.id={table}.model_id "
                f"AND m.project_id={table}.project_id AND m.tenant_id={table}.tenant_id "
                "AND m.deleted_at IS NULL)"
            )
        statements.append(
            f"CREATE POLICY parent_live ON fea.{table} AS RESTRICTIVE "
            f"USING({parent}) WITH CHECK({parent})"
        )
    # Physical deletion is reserved for the later retention/recovery module/operator.
    for table in ("projects", "models", "model_branches", "model_drafts"):
        statements.append(f"DROP POLICY scoped_delete ON fea.{table}")
    for statement in statements:
        op.execute(sa.text(statement))


def downgrade() -> None:
    raise RuntimeError(
        "FORWARD_REPAIR_REQUIRED: restore a verified backup or add a repair migration"
    )
