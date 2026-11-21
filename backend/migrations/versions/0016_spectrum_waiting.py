"""Reserved deferred spectra, claim blocking and one fenced actual-parent binding."""

from alembic import op

revision = "0016_spectrum_waiting"
down_revision = "0015_spectrum_exports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for sql in (
        """ALTER TABLE fea.analysis_jobs ADD COLUMN dependency_payload JSONB""",
        """CREATE FUNCTION fea.spectrum_bind_allowed(before_row fea.analysis_jobs,
 after_row fea.analysis_jobs) RETURNS boolean LANGUAGE sql AS $$
 SELECT coalesce(fea.is_queue_worker() AND before_row.kind='response_spectrum'
   AND after_row.kind=before_row.kind AND before_row.dependency_payload IS NOT NULL
   AND after_row.dependency_payload=before_row.dependency_payload
   AND before_row.task_payload IS NULL AND after_row.task_payload IS NOT NULL
   AND before_row.source_result_id IS NULL AND after_row.source_result_id IS NOT NULL
   AND before_row.state='running' AND after_row.state='running'
   AND after_row.active_attempt_id=before_row.active_attempt_id
   AND after_row.fencing_token=before_row.fencing_token
   AND after_row.source_job_id=before_row.source_job_id
   AND after_row.task_payload->'query'=before_row.dependency_payload->'query'
   AND after_row.task_payload->'wall_time_seconds'=
       before_row.dependency_payload->'wall_time_seconds'
   AND after_row.task_payload->'memory_mib'=before_row.dependency_payload->'memory_mib'
   AND EXISTS(SELECT 1 FROM fea.job_attempts a WHERE a.id=before_row.active_attempt_id
     AND a.job_id=before_row.id AND a.state='running'
     AND a.fencing_token=before_row.fencing_token AND a.lease_expires_at>clock_timestamp()
     AND a.deadline_at>clock_timestamp()),false) $$""",
        """ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind""",
        """ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK(
 (kind='analysis' AND task_payload IS NULL AND task_output IS NULL
   AND source_result_id IS NULL AND source_job_id IS NULL AND dependency_payload IS NULL) OR
 (kind='result_export' AND source_result_id IS NULL AND source_job_id IS NULL
   AND dependency_payload IS NULL AND jsonb_typeof(task_payload)='object'
   AND task_payload IS NOT NULL AND (task_output IS NULL OR jsonb_typeof(task_output)='object')) OR
 (kind='spectrum_export' AND source_result_id IS NOT NULL AND source_job_id IS NOT NULL
   AND dependency_payload IS NULL AND task_payload IS NOT NULL
   AND task_payload->>'version'='fea-spectrum-export-task/1'
   AND (task_output IS NULL OR task_output->>'version'='fea-spectrum-export-output/1')
   AND (state<>'succeeded' OR task_output IS NOT NULL)) OR
 (kind='response_spectrum'
   AND ((dependency_payload IS NULL AND source_job_id IS NULL AND source_result_id IS NOT NULL
     AND task_payload IS NOT NULL)
    OR (dependency_payload IS NOT NULL AND source_job_id IS NOT NULL
     AND dependency_payload->>'version'='fea-spectrum-dependency/1'
     AND ((task_payload IS NULL AND source_result_id IS NULL AND task_output IS NULL
       AND state<>'succeeded') OR (task_payload IS NOT NULL AND source_result_id IS NOT NULL))))
   AND (task_payload IS NULL OR task_payload->>'version'='fea-spectrum-task/1')
   AND (task_output IS NULL OR (task_output->>'version')
        IS NOT DISTINCT FROM 'fea-spectrum-output/1')
   AND (state<>'succeeded' OR task_output IS NOT NULL)))""",
        """CREATE FUNCTION fea.guard_spectrum_dependency() RETURNS trigger
        LANGUAGE plpgsql AS $$
 BEGIN
  IF TG_OP='UPDATE' AND NEW.dependency_payload IS DISTINCT FROM OLD.dependency_payload
  THEN RAISE EXCEPTION 'immutable deferred spectrum' USING ERRCODE='23514'; END IF;
  IF TG_OP='INSERT' AND NEW.dependency_payload IS NOT NULL THEN
   PERFORM pg_advisory_xact_lock(hashtextextended(NEW.source_job_id::text,0));
   IF NEW.kind<>'response_spectrum' OR NEW.task_payload IS NOT NULL
    OR NEW.source_result_id IS NOT NULL OR NEW.state<>'queued' OR NOT EXISTS(
     SELECT 1 FROM fea.analysis_jobs p JOIN fea.analysis_plans l ON l.id=p.plan_id
     WHERE p.id=NEW.source_job_id AND p.kind='analysis'
      AND ROW(p.tenant_id,p.project_id,p.revision_id,p.plan_id,p.plan_hash)
        IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,
          NEW.revision_id,NEW.plan_id,NEW.plan_hash)
      AND p.state IN ('queued','running','retry_wait','succeeded')
      AND l.payload->'request'->>'kind'='modal'
      AND NEW.dependency_payload->>'source_job_id'=p.id::text
      AND NEW.dependency_payload->>'source_plan_hash'=p.plan_hash
      AND NEW.dependency_payload->'query'->'modal'->>'revision_id'=p.revision_id::text
      AND NEW.dependency_payload->'query'->'modal'->'input'=
        l.payload->'execution'->'modal'->'analysis'
      AND NEW.dependency_payload->'query'->'modal'->>'mass_hash'=
        l.payload->'execution'->'modal'->>'mass_hash'
      AND NEW.dependency_payload->'query'->'modal'->>'dependency_hash'=
        l.payload->'execution'->'modal'->>'modal_dependency_hash'
      AND NEW.dependency_payload->'query'->'modal'->>'compiled_hash'=
        l.payload->'execution'->'modal'->>'compiled_hash'
      AND NEW.dependency_payload->'query'->'modal'->>'implementation_hash'=
        l.payload->'execution'->'modal'->>'runtime_source_hash'
      AND NEW.wall_ms=ceil((NEW.dependency_payload->>'wall_time_seconds')::numeric*1000)
      AND NEW.wall_ms BETWEEN 1 AND 120000
      AND NEW.memory_mib=(NEW.dependency_payload->>'memory_mib')::int
      AND NEW.memory_mib BETWEEN 32 AND 2048 AND NEW.max_attempts=1)
   THEN RAISE EXCEPTION 'invalid deferred modal parent' USING ERRCODE='23514'; END IF;
  END IF;
  RETURN NEW;
 END $$""",
        """CREATE TRIGGER a_spectrum_dependency_guard BEFORE INSERT OR UPDATE
         ON fea.analysis_jobs FOR EACH ROW EXECUTE FUNCTION fea.guard_spectrum_dependency()""",
        """CREATE OR REPLACE FUNCTION fea.guard_export_task() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='UPDATE' THEN
            IF NEW.kind IS DISTINCT FROM OLD.kind
              OR (NEW.task_payload IS DISTINCT FROM OLD.task_payload
                AND NOT fea.spectrum_bind_allowed(OLD,NEW))
              OR (NEW.task_output IS DISTINCT FROM OLD.task_output AND
                (OLD.task_output IS NOT NULL OR NOT fea.is_queue_worker() OR OLD.state<>'running'))
            THEN RAISE EXCEPTION 'immutable export task' USING ERRCODE='23514'; END IF;
          END IF;
          IF NEW.kind='result_export' AND NOT EXISTS(
            SELECT 1 FROM fea.result_sets r WHERE r.id::text=NEW.task_payload->>'source_result_id'
            AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
              IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
            AND r.payload->'manifest_artifact'->>'checksum'=
              NEW.task_payload->>'source_manifest_checksum')
          THEN RAISE EXCEPTION 'export source differs' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        """CREATE OR REPLACE FUNCTION fea.guard_spectrum_task() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='UPDATE' AND NEW.source_result_id IS DISTINCT FROM OLD.source_result_id
            AND NOT fea.spectrum_bind_allowed(OLD,NEW)
          THEN RAISE EXCEPTION 'immutable spectrum parent' USING ERRCODE='23514'; END IF;
          IF NEW.kind='response_spectrum' AND NEW.task_payload IS NOT NULL
            AND (TG_OP='INSERT' OR NEW.task_payload IS DISTINCT FROM OLD.task_payload) THEN
            PERFORM pg_advisory_xact_lock(hashtextextended(NEW.source_result_id::text,0));
            IF NOT EXISTS(SELECT 1 FROM fea.result_sets r WHERE r.id=NEW.source_result_id
              AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
                IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
              AND r.payload->>'schema_version'='fea-modal-result-set/1'
              AND (NEW.dependency_payload IS NULL OR r.job_id=NEW.source_job_id)
              AND NEW.task_payload->>'version'='fea-spectrum-task/1'
              AND NEW.task_payload->>'source_result_id'=r.id::text
              AND NEW.task_payload->>'source_manifest_checksum'=
                  r.payload->'manifest_artifact'->>'checksum'
              AND NEW.task_payload->>'source_raw_checksum'=r.payload->'raw_artifact'->>'checksum'
              AND NEW.task_payload->'query'->'modal'->>'input_hash'=
                  r.payload->'header'->'normalization'->'quality'->>'input_hash'
              AND NEW.task_payload->'query'->'modal'->'input'=
                  r.payload->'header'->'mass_evidence'->'input'
              AND NEW.task_payload->'query'->'modal'->>'mass_hash'=
                  r.payload->'header'->'mass_evidence'->>'mass_hash'
              AND NEW.task_payload->'query'->'modal'->>'dependency_hash'=
                  r.payload->'header'->'mass_evidence'->>'dependency_hash'
              AND NEW.task_payload->'query'->'modal'->>'implementation_hash'=
                  r.payload->'header'->'normalization'->>'implementation_hash'
              AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
              AND NEW.wall_ms BETWEEN 1 AND 120000
              AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
              AND NEW.memory_mib BETWEEN 32 AND 2048
              AND NOT EXISTS(SELECT 1 FROM fea.result_tombstones t WHERE t.result_id=r.id))
            THEN RAISE EXCEPTION 'invalid spectrum parent' USING ERRCODE='23514'; END IF;
          END IF;
          RETURN NEW;
        END $$""",
        """CREATE OR REPLACE FUNCTION fea.retain_spectrum_parent() RETURNS trigger
        LANGUAGE plpgsql AS $$
 DECLARE parent_job uuid;
 BEGIN
  SELECT job_id INTO parent_job FROM fea.result_sets WHERE id=NEW.result_id;
  PERFORM pg_advisory_xact_lock(hashtextextended(parent_job::text,0));
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.result_id::text,0));
  IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE
   (j.source_result_id=NEW.result_id OR
    (j.dependency_payload IS NOT NULL AND j.source_job_id=parent_job))
    AND j.state IN ('queued','running','retry_wait','cancel_requested'))
  THEN RAISE EXCEPTION 'live spectrum dependency' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END $$""",
    ):
        op.execute(sql)


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: deferred spectra are durable history")
