"""Project-scoped, append-only calculator input snapshots."""

from alembic import op

revision = "0029_project_tool_checks"
down_revision = "0028_analysis_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE fea.project_tool_checks (
        tenant_id UUID NOT NULL,
        project_id UUID NOT NULL,
        number INTEGER NOT NULL,
        created_by UUID NOT NULL,
        request_id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        tool_id VARCHAR(64) NOT NULL,
        target_kind VARCHAR(16) NOT NULL,
        target_reference VARCHAR(160) NOT NULL,
        input_version INTEGER NOT NULL,
        inputs JSONB NOT NULL,
        CONSTRAINT pk_project_tool_checks PRIMARY KEY (tenant_id, project_id, number),
        CONSTRAINT uq_tool_check_request UNIQUE (tenant_id, project_id, created_by, request_id),
        CONSTRAINT fk_tool_check_project FOREIGN KEY (tenant_id, project_id)
            REFERENCES fea.projects (tenant_id, id),
        CONSTRAINT fk_tool_check_creator FOREIGN KEY (tenant_id, created_by)
            REFERENCES fea.memberships (tenant_id, user_id),
        CONSTRAINT ck_project_tool_checks_number CHECK (number > 0),
        CONSTRAINT ck_project_tool_checks_kind
            CHECK (target_kind IN ('component','substructure','project')),
        CONSTRAINT ck_project_tool_checks_reference CHECK (btrim(target_reference) <> ''),
        CONSTRAINT ck_project_tool_checks_version CHECK (input_version > 0),
        CONSTRAINT ck_project_tool_checks_inputs CHECK (
            jsonb_typeof(inputs) = 'object' AND inputs <> '{}'::jsonb
            AND octet_length(inputs::text) <= 65536)
    )""")
    op.execute("ALTER TABLE fea.project_tool_checks ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE fea.project_tool_checks FORCE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON fea.project_tool_checks FROM PUBLIC")
    op.execute("""CREATE POLICY tool_checks_read ON fea.project_tool_checks FOR SELECT
        USING (fea.can_project(tenant_id, project_id, 'model:read'))""")
    op.execute("""CREATE POLICY tool_checks_create ON fea.project_tool_checks FOR INSERT
        WITH CHECK (created_by = fea.context_principal()
            AND fea.can_project(tenant_id, project_id, 'analysis:submit'))""")
    op.execute("""DO $$ DECLARE api_role name; BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fea_core_api') THEN
            GRANT SELECT, INSERT ON fea.project_tool_checks TO fea_core_api;
        END IF;
        FOR api_role IN SELECT rolname FROM pg_roles
            WHERE rolname ~ '^fea_api_[0-9a-f]{12}$' AND rolcanlogin
                AND NOT rolsuper AND NOT rolbypassrls
                AND has_table_privilege(oid, 'fea.model_revisions', 'INSERT')
        LOOP
            EXECUTE 'GRANT SELECT, INSERT ON fea.project_tool_checks TO ' || quote_ident(api_role);
        END LOOP;
        IF to_regprocedure('fea.free_tier_write_guard()') IS NOT NULL THEN
            CREATE TRIGGER fea_free_tier_guard_v1 BEFORE INSERT ON fea.project_tool_checks
                FOR EACH ROW EXECUTE FUNCTION fea.free_tier_write_guard();
        END IF;
    END $$""")


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: preserve project tool check history")
