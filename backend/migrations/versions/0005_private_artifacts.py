"""Private immutable artifact metadata/lifecycle. Scoped job/attempt FKs join in M13."""

import sqlalchemy as sa
from alembic import op

revision = "0005_private_artifacts"
down_revision = "0004_revision_publication"
branch_labels = None
depends_on = None

STATEMENTS = (
    """CREATE TABLE fea.artifacts (
    id uuid NOT NULL, tenant_id uuid NOT NULL, project_id uuid NOT NULL,
    created_by uuid NOT NULL, model_id uuid, revision_id uuid, job_id uuid, attempt_id uuid,
    kind varchar(20) NOT NULL, format varchar(8) NOT NULL, media_type varchar(64) NOT NULL,
    state varchar(20) NOT NULL, storage_key varchar(256) NOT NULL, store_id varchar(128) NOT NULL,
    byte_length bigint, checksum varchar(71), created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_artifacts PRIMARY KEY(id),
    CONSTRAINT uq_artifacts_scope UNIQUE(tenant_id,project_id,id),
    CONSTRAINT uq_artifacts_storage UNIQUE(store_id,storage_key),
    CONSTRAINT fk_artifacts_project FOREIGN KEY(tenant_id,project_id)
      REFERENCES fea.projects(tenant_id,id),
    CONSTRAINT fk_artifacts_creator FOREIGN KEY(tenant_id,created_by)
      REFERENCES fea.memberships(tenant_id,user_id),
    CONSTRAINT fk_artifacts_model FOREIGN KEY(tenant_id,project_id,model_id)
      REFERENCES fea.models(tenant_id,project_id,id),
    CONSTRAINT fk_artifacts_revision FOREIGN KEY(tenant_id,project_id,model_id,revision_id)
      REFERENCES fea.model_revisions(tenant_id,project_id,model_id,id),
    CONSTRAINT ck_artifacts_kind CHECK(
      kind IN ('input','diagnostic','result_field','result_manifest')),
    CONSTRAINT ck_artifacts_format CHECK(format IN ('json','npy','npz','bin')),
    CONSTRAINT ck_artifacts_state CHECK(
      state IN ('uploading','staged','published','failed','corrupt','deleting','deleted')),
    CONSTRAINT ck_artifacts_length CHECK(byte_length IS NULL OR byte_length>=0),
    CONSTRAINT ck_artifacts_checksum CHECK(checksum IS NULL OR checksum ~ '^sha256:[0-9a-f]{64}$'),
    CONSTRAINT ck_artifacts_revision_pair CHECK((model_id IS NULL)=(revision_id IS NULL)),
    CONSTRAINT ck_artifacts_complete CHECK(state NOT IN ('staged','published','corrupt')
      OR (byte_length IS NOT NULL AND checksum IS NOT NULL)),
    CONSTRAINT ck_artifacts_storage_scope CHECK(storage_key ~
      '^[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}[.](json|npy|npz|bin)$'
      AND split_part(storage_key,'/',1)=replace(tenant_id::text,'-','')
      AND split_part(storage_key,'/',2)=replace(project_id::text,'-',''))
    )""",
    "CREATE INDEX ix_artifacts_attempt_state "
    "ON fea.artifacts(tenant_id,project_id,attempt_id,state,id)",
    "ALTER TABLE fea.artifacts ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE fea.artifacts FORCE ROW LEVEL SECURITY",
    """CREATE POLICY scoped_read ON fea.artifacts FOR SELECT USING(
    (state='published' AND fea.can_project(tenant_id,project_id,'results:read')) OR
    (created_by=fea.context_principal()
      AND fea.can_project(tenant_id,project_id,'analysis:submit')) OR
    fea.can_project(tenant_id,project_id,'project:manage'))""",
    """CREATE POLICY scoped_insert ON fea.artifacts FOR INSERT WITH CHECK(
    state='uploading' AND created_by=fea.context_principal()
    AND fea.can_project(tenant_id,project_id,'analysis:submit'))""",
    """CREATE POLICY scoped_update ON fea.artifacts FOR UPDATE USING(
    (created_by=fea.context_principal() AND fea.can_project(tenant_id,project_id,'analysis:submit'))
    OR fea.can_project(tenant_id,project_id,'project:manage')) WITH CHECK(
    (created_by=fea.context_principal() AND fea.can_project(tenant_id,project_id,'analysis:submit'))
    OR fea.can_project(tenant_id,project_id,'project:manage'))""",
    """CREATE POLICY parent_live ON fea.artifacts AS RESTRICTIVE USING(
    EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=artifacts.project_id
      AND p.tenant_id=artifacts.tenant_id AND p.deleted_at IS NULL)
    AND (model_id IS NULL OR EXISTS(SELECT 1 FROM fea.models m
      WHERE m.id=artifacts.model_id AND m.project_id=artifacts.project_id
      AND m.tenant_id=artifacts.tenant_id AND m.deleted_at IS NULL)))
    WITH CHECK(EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=artifacts.project_id
      AND p.tenant_id=artifacts.tenant_id AND p.deleted_at IS NULL)
    AND (model_id IS NULL OR EXISTS(SELECT 1 FROM fea.models m
      WHERE m.id=artifacts.model_id AND m.project_id=artifacts.project_id
      AND m.tenant_id=artifacts.tenant_id AND m.deleted_at IS NULL)))""",
    """CREATE FUNCTION fea.guard_artifact_update() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(NEW.id,NEW.tenant_id,NEW.project_id,NEW.created_by,NEW.model_id,NEW.revision_id,
        NEW.job_id,NEW.attempt_id,NEW.storage_key,NEW.store_id,NEW.kind,NEW.format,
        NEW.media_type,NEW.created_at)
        IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.project_id,OLD.created_by,OLD.model_id,
        OLD.revision_id,OLD.job_id,OLD.attempt_id,OLD.storage_key,OLD.store_id,OLD.kind,
        OLD.format,OLD.media_type,OLD.created_at)
      THEN RAISE EXCEPTION 'immutable artifact identity' USING ERRCODE='23514'; END IF;
      IF (OLD.checksum IS NOT NULL AND NEW.checksum IS DISTINCT FROM OLD.checksum)
        OR (OLD.byte_length IS NOT NULL AND NEW.byte_length IS DISTINCT FROM OLD.byte_length)
      THEN RAISE EXCEPTION 'immutable artifact content reference' USING ERRCODE='23514'; END IF;
      IF NOT ((OLD.state='uploading' AND NEW.state IN ('staged','failed','deleting')) OR
        (OLD.state='staged' AND NEW.state IN ('published','corrupt','deleting')) OR
        (OLD.state='published' AND NEW.state='corrupt') OR
        (OLD.state IN ('failed','corrupt') AND NEW.state='deleting') OR
        (OLD.state='deleting' AND NEW.state='deleted') OR (OLD.state=NEW.state))
      THEN RAISE EXCEPTION 'invalid artifact lifecycle transition' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""",
    "CREATE TRIGGER immutable_artifact BEFORE UPDATE ON fea.artifacts "
    "FOR EACH ROW EXECUTE FUNCTION fea.guard_artifact_update()",
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: use a verified backup or a repair migration")
