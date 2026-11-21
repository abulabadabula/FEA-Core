"""Immutable, fenced result publication. Historical DDL is independent of runtime models."""

import sqlalchemy as sa
from alembic import op

revision = "0007_atomic_results"
down_revision = "0006_durable_queue"
branch_labels = None
depends_on = None

STATEMENTS = [
    """CREATE TABLE fea.result_sets (
      id UUID NOT NULL, job_id UUID NOT NULL, revision_id UUID NOT NULL, plan_id UUID NOT NULL,
      attempt_id UUID NOT NULL, fencing_token BIGINT NOT NULL, quality VARCHAR(20) NOT NULL,
      manifest_id UUID NOT NULL, fields_id UUID NOT NULL, raw_id UUID NOT NULL,
      payload JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL,
      tenant_id UUID NOT NULL, project_id UUID NOT NULL,
      CONSTRAINT pk_result_sets PRIMARY KEY(id),
      CONSTRAINT uq_result_job UNIQUE(job_id),
      CONSTRAINT uq_result_scope UNIQUE(tenant_id,project_id,id),
      CONSTRAINT fk_result_job FOREIGN KEY(tenant_id,project_id,revision_id,job_id)
        REFERENCES fea.analysis_jobs(tenant_id,project_id,revision_id,id),
      CONSTRAINT fk_result_plan FOREIGN KEY(tenant_id,project_id,revision_id,plan_id)
        REFERENCES fea.analysis_plans(tenant_id,project_id,revision_id,id),
      CONSTRAINT fk_result_attempt FOREIGN KEY(tenant_id,project_id,job_id,attempt_id)
        REFERENCES fea.job_attempts(tenant_id,project_id,job_id,id),
      CONSTRAINT fk_result_manifest_id FOREIGN KEY(tenant_id,project_id,manifest_id)
        REFERENCES fea.artifacts(tenant_id,project_id,id),
      CONSTRAINT fk_result_fields_id FOREIGN KEY(tenant_id,project_id,fields_id)
        REFERENCES fea.artifacts(tenant_id,project_id,id),
      CONSTRAINT fk_result_raw_id FOREIGN KEY(tenant_id,project_id,raw_id)
        REFERENCES fea.artifacts(tenant_id,project_id,id),
      CONSTRAINT ck_result_sets_quality CHECK(quality IN ('passed','warning') AND fencing_token>0),
      CONSTRAINT ck_result_sets_payload CHECK(
        (payload->>'result_id') IS NOT DISTINCT FROM id::text AND
        (payload->>'job_id') IS NOT DISTINCT FROM job_id::text AND
        (payload->>'quality') IS NOT DISTINCT FROM quality)
    )""",
    "ALTER TABLE fea.result_sets ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE fea.result_sets FORCE ROW LEVEL SECURITY",
    """CREATE POLICY result_read ON fea.result_sets FOR SELECT USING(
      fea.is_queue_worker() OR fea.can_project(tenant_id,project_id,'results:read'))""",
    """CREATE POLICY result_insert ON fea.result_sets FOR INSERT
      WITH CHECK(fea.is_queue_worker())""",
    """CREATE POLICY result_parent_live ON fea.result_sets AS RESTRICTIVE USING(
      fea.is_queue_worker() OR EXISTS(SELECT 1 FROM fea.analysis_jobs j
        WHERE j.id=result_sets.job_id AND j.tenant_id=result_sets.tenant_id
        AND j.project_id=result_sets.project_id AND j.state='succeeded'))""",
    """CREATE TRIGGER immutable_result BEFORE UPDATE OR DELETE ON fea.result_sets
      FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable()""",
    """CREATE POLICY result_worker_read ON fea.artifacts FOR SELECT
      USING(fea.is_queue_worker() AND job_id IS NOT NULL)""",
    """CREATE POLICY result_worker_update ON fea.artifacts FOR UPDATE
      USING(fea.is_queue_worker() AND job_id IS NOT NULL)
      WITH CHECK(fea.is_queue_worker() AND job_id IS NOT NULL)""",
    "DROP POLICY parent_live ON fea.artifacts",
    """CREATE POLICY parent_live ON fea.artifacts AS RESTRICTIVE USING(
      fea.is_queue_worker() OR (EXISTS(SELECT 1 FROM fea.projects p
        WHERE p.id=artifacts.project_id AND p.tenant_id=artifacts.tenant_id
        AND p.deleted_at IS NULL) AND (model_id IS NULL OR EXISTS(SELECT 1 FROM fea.models m
        WHERE m.id=artifacts.model_id AND m.project_id=artifacts.project_id
        AND m.tenant_id=artifacts.tenant_id AND m.deleted_at IS NULL))))""",
    """CREATE FUNCTION fea.result_insert_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE j fea.analysis_jobs; a fea.job_attempts; x fea.artifacts; ref jsonb;
    BEGIN
      SELECT * INTO j FROM fea.analysis_jobs WHERE id=NEW.job_id FOR NO KEY UPDATE;
      SELECT * INTO a FROM fea.job_attempts WHERE id=NEW.attempt_id FOR NO KEY UPDATE;
      IF NOT fea.is_queue_worker() OR j.id IS NULL OR a.id IS NULL OR
        ROW(j.tenant_id,j.project_id,j.revision_id,j.plan_id,j.active_attempt_id,j.fencing_token)
        IS DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id,
          NEW.attempt_id,NEW.fencing_token) OR j.state NOT IN ('running','cancel_requested')
        OR a.job_id<>j.id OR a.fencing_token<>NEW.fencing_token OR a.state<>'running'
        OR a.lease_expires_at<=clock_timestamp() OR a.deadline_at<=clock_timestamp()
      THEN RAISE EXCEPTION 'result ownership lost' USING ERRCODE='23514'; END IF;
      IF NEW.manifest_id=NEW.fields_id OR NEW.manifest_id=NEW.raw_id OR NEW.fields_id=NEW.raw_id
      THEN RAISE EXCEPTION 'distinct result artifacts required' USING ERRCODE='23514'; END IF;
      FOR x IN SELECT * FROM fea.artifacts
        WHERE id IN (NEW.manifest_id,NEW.fields_id,NEW.raw_id) FOR UPDATE LOOP
        ref := CASE WHEN x.id=NEW.manifest_id THEN NEW.payload->'manifest_artifact'
          WHEN x.id=NEW.fields_id THEN NEW.payload->'fields_artifact'
          ELSE NEW.payload->'raw_artifact' END;
        IF ROW(x.tenant_id,x.project_id,x.revision_id,x.job_id,x.attempt_id,x.created_by)
          IS DISTINCT FROM ROW(j.tenant_id,j.project_id,j.revision_id,j.id,a.id,j.created_by)
          OR x.state<>'staged' OR (ref->>'artifact_id') IS DISTINCT FROM x.id::text
          OR (ref->>'checksum') IS DISTINCT FROM x.checksum
          OR (ref->>'byte_length') IS DISTINCT FROM x.byte_length::text
        THEN RAISE EXCEPTION 'invalid result artifact' USING ERRCODE='23514'; END IF;
      END LOOP;
      RETURN NEW;
    END $$""",
    """CREATE TRIGGER result_insert_guard BEFORE INSERT ON fea.result_sets
      FOR EACH ROW EXECUTE FUNCTION fea.result_insert_guard()""",
    """CREATE FUNCTION fea.result_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a
        ON a.job_id=j.id AND a.id=NEW.attempt_id WHERE j.id=NEW.job_id AND j.state='succeeded'
        AND j.active_attempt_id IS NULL AND j.reserved_ms=0 AND j.error_code IS NULL
        AND a.state='succeeded' AND a.fencing_token=NEW.fencing_token
        AND a.lease_expires_at>clock_timestamp() AND a.deadline_at>clock_timestamp())
        OR (SELECT count(*) FROM fea.artifacts WHERE
          id IN (NEW.manifest_id,NEW.fields_id,NEW.raw_id) AND state='published')<>3
      THEN RAISE EXCEPTION 'incomplete result publication' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""",
    """CREATE CONSTRAINT TRIGGER result_commit_guard AFTER INSERT ON fea.result_sets
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.result_commit_guard()""",
    """CREATE FUNCTION fea.job_artifact_publication_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.job_id IS NOT NULL AND OLD.state='staged' AND NEW.state='published'
        AND (NOT fea.is_queue_worker() OR NOT EXISTS(SELECT 1 FROM fea.result_sets r
          WHERE r.job_id=NEW.job_id AND r.attempt_id=NEW.attempt_id
          AND NEW.id IN (r.manifest_id,r.fields_id,r.raw_id)))
      THEN RAISE EXCEPTION 'job artifact requires fenced result' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""",
    """CREATE TRIGGER job_artifact_publication_guard BEFORE UPDATE ON fea.artifacts
      FOR EACH ROW EXECUTE FUNCTION fea.job_artifact_publication_guard()""",
    """CREATE OR REPLACE FUNCTION fea.queue_job_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(NEW.id,NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id,NEW.plan_hash,
        NEW.created_by,NEW.identity,NEW.key_hash,NEW.request_hash,NEW.resource_class,
        NEW.max_attempts,NEW.wall_ms,NEW.memory_mib,NEW.created_at)
        IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.project_id,OLD.revision_id,OLD.plan_id,
        OLD.plan_hash,OLD.created_by,OLD.identity,OLD.key_hash,OLD.request_hash,OLD.resource_class,
        OLD.max_attempts,OLD.wall_ms,OLD.memory_mib,OLD.created_at)
      THEN RAISE EXCEPTION 'immutable job execution' USING ERRCODE='23514'; END IF;
      IF NEW.event_sequence<OLD.event_sequence OR NEW.fencing_token<OLD.fencing_token
        OR NEW.attempt_count<OLD.attempt_count OR NEW.spent_ms<OLD.spent_ms
        OR NEW.reserved_ms>OLD.reserved_ms
      THEN RAISE EXCEPTION 'non-monotonic queue update' USING ERRCODE='23514'; END IF;
      IF OLD.state IN ('succeeded','failed','cancelled')
      THEN RAISE EXCEPTION 'terminal job immutable' USING ERRCODE='23514'; END IF;
      IF NEW.state='succeeded' AND (NOT fea.is_queue_worker() OR NOT EXISTS(
        SELECT 1 FROM fea.result_sets r WHERE r.job_id=OLD.id
          AND r.attempt_id=OLD.active_attempt_id AND r.fencing_token=OLD.fencing_token))
      THEN RAISE EXCEPTION 'fenced result required' USING ERRCODE='23514'; END IF;
      IF NOT fea.is_queue_worker() AND NOT (
        (OLD.state IN ('queued','retry_wait') AND NEW.state='cancelled') OR
        (OLD.state='running' AND NEW.state='cancel_requested'))
      THEN RAISE EXCEPTION 'worker role required' USING ERRCODE='42501'; END IF;
      IF NOT (OLD.state=NEW.state OR
        (OLD.state='queued' AND NEW.state IN ('running','cancelled','failed')) OR
        (OLD.state='retry_wait' AND NEW.state IN ('queued','cancelled','failed')) OR
        (OLD.state='running' AND NEW.state IN
          ('cancel_requested','retry_wait','failed','succeeded')) OR
        (OLD.state='cancel_requested' AND NEW.state IN ('cancelled','failed','succeeded')))
      THEN RAISE EXCEPTION 'invalid queue transition' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""",
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: use a verified backup or a repair migration")
