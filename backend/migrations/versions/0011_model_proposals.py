"""Append-only scoped model proposals and atomic application receipts."""

from alembic import op

revision = "0011_model_proposals"
down_revision = "0010_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for statement in (
        """CREATE TABLE fea.model_proposals (
        id UUID PRIMARY KEY, tenant_id UUID NOT NULL, project_id UUID NOT NULL,
        model_id UUID NOT NULL, branch_id UUID NOT NULL, base_revision_id UUID NOT NULL,
        created_by UUID NOT NULL, created_at TIMESTAMPTZ NOT NULL,
        proposal_hash VARCHAR(71) NOT NULL, payload JSONB NOT NULL,
        CONSTRAINT uq_proposal_scope UNIQUE(tenant_id,project_id,id),
        CONSTRAINT fk_proposal_branch FOREIGN KEY(tenant_id,project_id,model_id,branch_id)
          REFERENCES fea.model_branches(tenant_id,project_id,model_id,id),
        CONSTRAINT fk_proposal_base FOREIGN KEY(tenant_id,project_id,model_id,base_revision_id)
          REFERENCES fea.model_revisions(tenant_id,project_id,model_id,id),
        CONSTRAINT fk_proposal_creator FOREIGN KEY(tenant_id,created_by)
          REFERENCES fea.memberships(tenant_id,user_id),
        CONSTRAINT ck_model_proposals_payload_object CHECK(jsonb_typeof(payload)='object'))""",
        """CREATE TABLE fea.proposal_applications (
        proposal_id UUID PRIMARY KEY, tenant_id UUID NOT NULL, project_id UUID NOT NULL,
        model_id UUID NOT NULL, revision_id UUID NOT NULL, applied_by UUID NOT NULL,
        key_hash VARCHAR(71) NOT NULL, payload JSONB NOT NULL,
        CONSTRAINT uq_proposal_apply_key UNIQUE(tenant_id,project_id,applied_by,key_hash),
        CONSTRAINT fk_application_proposal FOREIGN KEY(tenant_id,project_id,proposal_id)
          REFERENCES fea.model_proposals(tenant_id,project_id,id),
        CONSTRAINT fk_application_revision FOREIGN KEY(tenant_id,project_id,model_id,revision_id)
          REFERENCES fea.model_revisions(tenant_id,project_id,model_id,id),
        CONSTRAINT fk_application_actor FOREIGN KEY(tenant_id,applied_by)
          REFERENCES fea.memberships(tenant_id,user_id),
        CONSTRAINT ck_proposal_applications_payload_object
          CHECK(jsonb_typeof(payload)='object'))""",
        """CREATE FUNCTION fea.proposal_visible(t uuid,p uuid,m uuid) RETURNS boolean
        LANGUAGE sql STABLE AS $$ SELECT fea.can_project(t,p,'model:read')
          AND EXISTS(SELECT 1 FROM fea.models WHERE tenant_id=t AND project_id=p
                     AND id=m AND deleted_at IS NULL) $$""",
        """CREATE FUNCTION fea.guard_proposal_application() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NOT EXISTS(SELECT 1 FROM fea.model_proposals p
            JOIN fea.model_revisions r ON r.id=NEW.revision_id
            WHERE p.id=NEW.proposal_id AND p.tenant_id=NEW.tenant_id
              AND p.project_id=NEW.project_id AND p.model_id=NEW.model_id
              AND r.tenant_id=p.tenant_id AND r.project_id=p.project_id
              AND r.model_id=p.model_id AND r.branch_id=p.branch_id
              AND r.base_revision_id=p.base_revision_id AND r.created_by=NEW.applied_by
              AND r.content_hash=p.payload->>'candidate_hash'
              AND (jsonb_array_length(p.payload->'protected_domains')=0
                   OR fea.can_project(p.tenant_id,p.project_id,'project:manage')))
          THEN RAISE EXCEPTION 'proposal application differs' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        """CREATE TRIGGER application_reference BEFORE INSERT ON fea.proposal_applications
        FOR EACH ROW EXECUTE FUNCTION fea.guard_proposal_application()""",
    ):
        op.execute(statement)
    for table in ("model_proposals", "proposal_applications"):
        actor = "created_by" if table == "model_proposals" else "applied_by"
        action = "model:write" if table == "model_proposals" else "proposal:apply"
        op.execute(f"ALTER TABLE fea.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE fea.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON fea.{table} FROM PUBLIC")
        op.execute(f"""CREATE POLICY proposal_read ON fea.{table} FOR SELECT
        USING(fea.proposal_visible(tenant_id,project_id,model_id))""")
        op.execute(f"""CREATE POLICY proposal_insert ON fea.{table} FOR INSERT WITH CHECK(
        fea.proposal_visible(tenant_id,project_id,model_id)
        AND fea.can_project(tenant_id,project_id,'{action}')
        AND {actor}=fea.context_principal())""")
        op.execute(f"""CREATE TRIGGER immutable_proposal BEFORE UPDATE OR DELETE ON fea.{table}
        FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable()""")


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: proposals are immutable history")
