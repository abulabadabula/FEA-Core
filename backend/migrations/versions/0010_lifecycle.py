"""Append-only result tombstones and operator-only maintenance audit; no data purge."""

from alembic import op

revision = "0010_lifecycle"
down_revision = "0009_runtime_services"
branch_labels = None
depends_on = None


def upgrade() -> None:
    statements = (
        """CREATE TABLE fea.result_tombstones (
            result_id UUID PRIMARY KEY, tenant_id UUID NOT NULL, project_id UUID NOT NULL,
            created_by UUID NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            manifest_id UUID NOT NULL, fields_id UUID NOT NULL, raw_id UUID NOT NULL,
            FOREIGN KEY(tenant_id,project_id,result_id)
                REFERENCES fea.result_sets(tenant_id,project_id,id),
            FOREIGN KEY(tenant_id,created_by)
                REFERENCES fea.memberships(tenant_id,user_id),
            FOREIGN KEY(tenant_id,project_id,manifest_id)
                REFERENCES fea.artifacts(tenant_id,project_id,id),
            FOREIGN KEY(tenant_id,project_id,fields_id)
                REFERENCES fea.artifacts(tenant_id,project_id,id),
            FOREIGN KEY(tenant_id,project_id,raw_id)
                REFERENCES fea.artifacts(tenant_id,project_id,id))""",
        "ALTER TABLE fea.result_tombstones ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE fea.result_tombstones FORCE ROW LEVEL SECURITY",
        "REVOKE ALL ON fea.result_tombstones FROM PUBLIC",
        """CREATE POLICY tombstone_read ON fea.result_tombstones FOR SELECT USING(
            fea.is_queue_worker() OR fea.can_project(tenant_id,project_id,'results:read'))""",
        """CREATE POLICY tombstone_insert ON fea.result_tombstones FOR INSERT WITH CHECK(
            fea.can_project(tenant_id,project_id,'project:manage') AND
            created_by::text=current_setting('fea.principal_id',true))""",
        """CREATE FUNCTION fea.guard_result_tombstone() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              IF NOT EXISTS(SELECT 1 FROM fea.result_sets r WHERE r.id=NEW.result_id
                AND ROW(r.tenant_id,r.project_id,r.manifest_id,r.fields_id,r.raw_id)
                IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.manifest_id,
                  NEW.fields_id,NEW.raw_id))
              THEN RAISE EXCEPTION 'result tombstone reference differs'
                USING ERRCODE='23514'; END IF;
              RETURN NEW;
            END $$""",
        """CREATE TRIGGER tombstone_reference BEFORE INSERT ON fea.result_tombstones
            FOR EACH ROW EXECUTE FUNCTION fea.guard_result_tombstone()""",
        """CREATE TRIGGER immutable_tombstone BEFORE UPDATE OR DELETE ON fea.result_tombstones
            FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable()""",
        """CREATE POLICY result_not_deleted ON fea.result_sets AS RESTRICTIVE FOR SELECT USING(
            fea.is_queue_worker() OR NOT EXISTS(SELECT 1 FROM fea.result_tombstones t
                WHERE t.result_id=result_sets.id))""",
        """CREATE POLICY artifact_result_not_deleted ON fea.artifacts
            AS RESTRICTIVE FOR SELECT USING(
            fea.is_queue_worker() OR NOT EXISTS(SELECT 1 FROM fea.result_tombstones t
                WHERE t.tenant_id=artifacts.tenant_id AND t.project_id=artifacts.project_id
                AND artifacts.id IN (t.manifest_id,t.fields_id,t.raw_id)))""",
        """CREATE TABLE fea.maintenance_audit (
            id UUID PRIMARY KEY, action VARCHAR(24) NOT NULL,
            tenant_id UUID, project_id UUID, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            details JSONB NOT NULL, CHECK(jsonb_typeof(details)='object'))""",
        "ALTER TABLE fea.maintenance_audit ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE fea.maintenance_audit FORCE ROW LEVEL SECURITY",
        "REVOKE ALL ON fea.maintenance_audit FROM PUBLIC",
        """CREATE TRIGGER immutable_maintenance_audit BEFORE UPDATE OR DELETE
            ON fea.maintenance_audit
            FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable()""",
    )
    for statement in statements:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: restore a verified backup or repair forward")
