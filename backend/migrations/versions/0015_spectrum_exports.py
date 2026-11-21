"""Scoped spectrum CSV tasks and fenced publication in the existing queue."""

from alembic import op

revision = "0015_spectrum_exports"
down_revision = "0014_spectrum_publication"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for sql in (
        "ALTER TABLE fea.analysis_jobs ADD COLUMN source_job_id UUID",
        """ALTER TABLE fea.analysis_jobs ADD CONSTRAINT fk_spectrum_export_source
          FOREIGN KEY(tenant_id,project_id,source_job_id)
          REFERENCES fea.analysis_jobs(tenant_id,project_id,id)""",
        "ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind",
        """ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK(
          (kind='analysis' AND task_payload IS NULL AND task_output IS NULL
            AND source_result_id IS NULL AND source_job_id IS NULL) OR
          (kind='result_export' AND source_result_id IS NULL AND source_job_id IS NULL
            AND task_payload IS NOT NULL AND jsonb_typeof(task_payload)='object'
            AND (task_output IS NULL OR jsonb_typeof(task_output)='object')) OR
          (kind='response_spectrum' AND source_result_id IS NOT NULL AND source_job_id IS NULL
            AND task_payload IS NOT NULL AND jsonb_typeof(task_payload)='object'
            AND (task_output IS NULL OR task_output->>'version'='fea-spectrum-output/1')
            AND (state<>'succeeded' OR task_output IS NOT NULL)) OR
          (kind='spectrum_export' AND source_result_id IS NOT NULL AND source_job_id IS NOT NULL
            AND task_payload IS NOT NULL AND jsonb_typeof(task_payload)='object'
            AND task_payload->>'version'='fea-spectrum-export-task/1'
            AND (task_output IS NULL OR task_output->>'version'='fea-spectrum-export-output/1')
            AND (state<>'succeeded' OR task_output IS NOT NULL)))""",
        """CREATE FUNCTION fea.guard_spectrum_export() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='UPDATE' AND NEW.source_job_id IS DISTINCT FROM OLD.source_job_id
          THEN RAISE EXCEPTION 'immutable spectrum export source' USING ERRCODE='23514'; END IF;
          IF NEW.kind='spectrum_export' AND TG_OP='INSERT' THEN
            PERFORM pg_advisory_xact_lock(hashtextextended(NEW.source_result_id::text,0));
            IF NOT EXISTS(SELECT 1 FROM fea.analysis_jobs s
              JOIN fea.result_sets r ON r.id=NEW.source_result_id
              JOIN fea.artifacts a ON a.id::text=s.task_output->'artifact'->>'artifact_id'
              WHERE s.id=NEW.source_job_id AND s.kind='response_spectrum' AND s.state='succeeded'
                AND s.source_result_id=r.id
                AND ROW(s.tenant_id,s.project_id,s.revision_id,s.plan_id,s.plan_hash)
                  IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,
                    NEW.plan_id,NEW.plan_hash)
                AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
                  IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
                AND NEW.task_payload->>'source_job_id'=s.id::text
                AND NEW.task_payload->>'source_result_id'=r.id::text
                AND NEW.task_payload->>'source_manifest_checksum'=
                  r.payload->'manifest_artifact'->>'checksum'
                AND NEW.task_payload->'source'->'source'->'source'=s.task_payload
                AND NEW.task_payload->'source'->'source'->'output'=s.task_output
                AND NEW.task_payload->'source'->'source'->'job'->>'job_id'=s.id::text
                AND NEW.task_payload->'source'->'source'->'job'->>'project_id'=s.project_id::text
                AND NEW.task_payload->'source'->'source'->'job'->>'revision_id'=s.revision_id::text
                AND NEW.task_payload->'source'->'source'->'job'->>'plan_id'=s.plan_id::text
                AND NEW.task_payload->'source'->'source'->'job'->>'plan_hash'=s.plan_hash
                AND NEW.task_payload->'source'->'source'->'job'->>'state'='succeeded'
                AND NEW.task_payload->'request'->>'format'='csv'
                AND NEW.task_payload->'request'->>'expected_receipt_checksum'=a.checksum
                AND a.state='published' AND a.kind='result_manifest' AND a.format='json'
                AND a.job_id=s.id AND a.tenant_id=s.tenant_id AND a.project_id=s.project_id
                AND a.checksum=s.task_output->'artifact'->>'checksum'
                AND a.byte_length::text=s.task_output->'artifact'->>'byte_length'
                AND NEW.wall_ms=30000 AND NEW.memory_mib=256 AND NEW.max_attempts=1
                AND NOT EXISTS(SELECT 1 FROM fea.result_tombstones t WHERE t.result_id=r.id))
            THEN RAISE EXCEPTION 'invalid spectrum export source' USING ERRCODE='23514'; END IF;
          END IF;
          IF NEW.kind='spectrum_export' AND NEW.state='succeeded' THEN
            IF NOT fea.is_queue_worker() OR NOT EXISTS(
              SELECT 1 FROM fea.artifacts x JOIN fea.job_attempts a ON a.id=x.attempt_id
              WHERE x.id::text=NEW.task_output->'artifact'->>'artifact_id'
                AND x.job_id=NEW.id AND x.tenant_id=NEW.tenant_id AND x.project_id=NEW.project_id
                AND x.kind='result_export' AND x.format='csv' AND x.state='published'
                AND x.checksum=NEW.task_output->'artifact'->>'checksum'
                AND x.byte_length::text=NEW.task_output->'artifact'->>'byte_length'
                AND NEW.task_output->'conversion'->>'checksum'=x.checksum
                AND NEW.task_output->'conversion'->>'byte_length'=x.byte_length::text
                AND NEW.task_output->'conversion'->>'export_job_id'=NEW.id::text
                AND NEW.task_output->'conversion'->>'export_attempt_id'=a.id::text
                AND NEW.task_output->'conversion'->>'source_receipt_checksum'=
                  NEW.task_payload->'request'->>'expected_receipt_checksum'
                AND a.job_id=NEW.id AND a.id=OLD.active_attempt_id
                AND a.fencing_token=OLD.fencing_token AND a.state IN ('running','succeeded')
                AND a.lease_expires_at>clock_timestamp() AND a.deadline_at>clock_timestamp())
            THEN RAISE EXCEPTION 'fenced spectrum export required' USING ERRCODE='23514'; END IF;
          END IF;
          RETURN NEW;
        END $$""",
        "CREATE TRIGGER a_spectrum_export_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs "
        "FOR EACH ROW EXECUTE FUNCTION fea.guard_spectrum_export()",
        """CREATE OR REPLACE FUNCTION fea.job_artifact_publication_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.job_id IS NOT NULL AND OLD.state='staged' AND NEW.state='published'
            AND (NOT fea.is_queue_worker() OR NOT (
              EXISTS(SELECT 1 FROM fea.result_sets r WHERE r.job_id=NEW.job_id
                AND r.attempt_id=NEW.attempt_id
                AND NEW.id IN (r.manifest_id,r.fields_id,r.raw_id)) OR
              EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a
                ON a.id=j.active_attempt_id WHERE j.id=NEW.job_id AND j.state='running'
                AND a.id=NEW.attempt_id AND a.state='running' AND a.fencing_token=j.fencing_token
                AND a.lease_expires_at>clock_timestamp() AND a.deadline_at>clock_timestamp()
                AND ((j.kind='result_export' AND NEW.kind='result_export') OR
                     (j.kind='response_spectrum' AND NEW.kind='result_manifest'
                       AND NEW.format='json') OR
                     (j.kind='spectrum_export' AND NEW.kind='result_export' AND NEW.format='csv'))
                AND j.task_output->'artifact'->>'artifact_id'=NEW.id::text
                AND j.task_output->'artifact'->>'checksum'=NEW.checksum
                AND j.task_output->'artifact'->>'byte_length'=NEW.byte_length::text)))
          THEN RAISE EXCEPTION 'job artifact requires fenced publication'
            USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        """CREATE FUNCTION fea.spectrum_export_output_commit_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.kind='spectrum_export' AND NEW.task_output IS NOT NULL AND NOT EXISTS(
            SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.id AND j.state='succeeded'
              AND j.task_output=NEW.task_output)
          THEN RAISE EXCEPTION 'partial spectrum export commit' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        "CREATE CONSTRAINT TRIGGER spectrum_export_output_commit_guard AFTER UPDATE "
        "ON fea.analysis_jobs DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION fea.spectrum_export_output_commit_guard()",
    ):
        op.execute(sql)


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: spectrum export tasks are durable history")
