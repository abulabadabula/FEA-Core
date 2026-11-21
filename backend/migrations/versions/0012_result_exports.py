"""Typed export tasks in the existing queue and fenced atomic export publication."""

from alembic import op

revision = "0012_result_exports"
down_revision = "0011_model_proposals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for statement in (
        "ALTER TABLE fea.analysis_jobs ADD COLUMN kind VARCHAR(20) NOT NULL DEFAULT 'analysis', ADD COLUMN task_payload JSONB, ADD COLUMN task_output JSONB",
        """ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK(
          (kind='analysis' AND task_payload IS NULL AND task_output IS NULL) OR
          (kind='result_export' AND task_payload IS NOT NULL AND
           jsonb_typeof(task_payload)='object' AND (task_output IS NULL OR
           jsonb_typeof(task_output)='object')))""",
        "ALTER TABLE fea.artifacts DROP CONSTRAINT ck_artifacts_kind, DROP CONSTRAINT ck_artifacts_format, DROP CONSTRAINT ck_artifacts_storage_scope",
        "ALTER TABLE fea.artifacts ADD CONSTRAINT ck_artifacts_kind CHECK(kind IN ('input','diagnostic','result_field','result_manifest','result_export'))",
        "ALTER TABLE fea.artifacts ADD CONSTRAINT ck_artifacts_format CHECK(format IN ('json','npy','npz','bin','csv'))",
        """ALTER TABLE fea.artifacts ADD CONSTRAINT ck_artifacts_storage_scope CHECK(storage_key ~
          '^[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}[.](json|npy|npz|bin|csv)$'
          AND split_part(storage_key,'/',1)=replace(tenant_id::text,'-','')
          AND split_part(storage_key,'/',2)=replace(project_id::text,'-',''))""",
        """CREATE FUNCTION fea.guard_export_task() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='UPDATE' THEN
            IF ROW(NEW.kind,NEW.task_payload) IS DISTINCT FROM ROW(OLD.kind,OLD.task_payload)
              OR (NEW.task_output IS DISTINCT FROM OLD.task_output AND
                (OLD.task_output IS NOT NULL OR NOT fea.is_queue_worker() OR OLD.state<>'running'))
            THEN RAISE EXCEPTION 'immutable export task' USING ERRCODE='23514'; END IF;
          END IF;
          IF NEW.kind='result_export' AND NOT EXISTS(
            SELECT 1 FROM fea.result_sets r WHERE r.id::text=NEW.task_payload->>'source_result_id'
            AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
              IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
            AND r.payload->'manifest_artifact'->>'checksum'=NEW.task_payload->>'source_manifest_checksum')
          THEN RAISE EXCEPTION 'export source differs' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        "CREATE TRIGGER a_export_task_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs FOR EACH ROW EXECUTE FUNCTION fea.guard_export_task()",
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
          IF NEW.state='succeeded' AND (NOT fea.is_queue_worker() OR
            (NEW.kind='analysis' AND NOT EXISTS(SELECT 1 FROM fea.result_sets r WHERE
              r.job_id=OLD.id AND r.attempt_id=OLD.active_attempt_id AND r.fencing_token=OLD.fencing_token)) OR
            (NEW.kind='result_export' AND NOT EXISTS(SELECT 1 FROM fea.artifacts a WHERE
              a.id::text=NEW.task_output->'artifact'->>'artifact_id' AND a.job_id=NEW.id
              AND a.attempt_id=OLD.active_attempt_id AND a.state='published' AND a.kind='result_export'
              AND a.checksum=NEW.task_output->'artifact'->>'checksum'
              AND a.byte_length::text=NEW.task_output->'artifact'->>'byte_length')))
          THEN RAISE EXCEPTION 'fenced publication required' USING ERRCODE='23514'; END IF;
          IF NOT fea.is_queue_worker() AND NOT (
            (OLD.state IN ('queued','retry_wait') AND NEW.state='cancelled') OR
            (OLD.state='running' AND NEW.state='cancel_requested'))
          THEN RAISE EXCEPTION 'worker role required' USING ERRCODE='42501'; END IF;
          IF NOT (OLD.state=NEW.state OR
            (OLD.state='queued' AND NEW.state IN ('running','cancelled','failed')) OR
            (OLD.state='retry_wait' AND NEW.state IN ('queued','cancelled','failed')) OR
            (OLD.state='running' AND NEW.state IN ('cancel_requested','retry_wait','failed','succeeded')) OR
            (OLD.state='cancel_requested' AND NEW.state IN ('cancelled','failed','succeeded')))
          THEN RAISE EXCEPTION 'invalid queue transition' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        """CREATE OR REPLACE FUNCTION fea.job_artifact_publication_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.job_id IS NOT NULL AND OLD.state='staged' AND NEW.state='published'
            AND (NOT fea.is_queue_worker() OR NOT (
              EXISTS(SELECT 1 FROM fea.result_sets r WHERE r.job_id=NEW.job_id
                AND r.attempt_id=NEW.attempt_id AND NEW.id IN (r.manifest_id,r.fields_id,r.raw_id)) OR
              EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a ON a.id=j.active_attempt_id
                WHERE j.id=NEW.job_id AND j.kind='result_export' AND j.state='running'
                AND a.id=NEW.attempt_id AND a.state='running' AND a.fencing_token=j.fencing_token
                AND a.lease_expires_at>clock_timestamp() AND a.deadline_at>clock_timestamp()
                AND NEW.kind='result_export' AND j.task_output->'artifact'->>'artifact_id'=NEW.id::text
                AND j.task_output->'artifact'->>'checksum'=NEW.checksum
                AND j.task_output->'artifact'->>'byte_length'=NEW.byte_length::text)))
          THEN RAISE EXCEPTION 'job artifact requires fenced publication' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        """CREATE FUNCTION fea.export_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.kind='result_export' AND NEW.state='published' AND NOT EXISTS(
            SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a ON a.job_id=j.id
            WHERE j.id=NEW.job_id AND j.state='succeeded' AND a.state='succeeded'
            AND a.id=NEW.attempt_id AND a.fencing_token=j.fencing_token
            AND j.task_output->'artifact'->>'artifact_id'=NEW.id::text)
          THEN RAISE EXCEPTION 'export publication incomplete' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        "CREATE CONSTRAINT TRIGGER export_commit_guard AFTER UPDATE ON fea.artifacts DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.export_commit_guard()",
        """CREATE POLICY export_source_live ON fea.artifacts AS RESTRICTIVE FOR SELECT USING(
          fea.is_queue_worker() OR kind<>'result_export' OR NOT EXISTS(
            SELECT 1 FROM fea.analysis_jobs j JOIN fea.result_tombstones t
              ON t.result_id::text=j.task_payload->>'source_result_id'
            WHERE j.id=artifacts.job_id))""",
    ):
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: export tasks are durable history")
