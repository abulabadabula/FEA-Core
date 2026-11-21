"""Fenced typed spectrum receipt publication in the shared queue."""

from alembic import op

revision = "0014_spectrum_publication"
down_revision = "0013_spectrum_tasks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for sql in (
        "ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind",
        """ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK(
          (kind='analysis' AND task_payload IS NULL AND task_output IS NULL
            AND source_result_id IS NULL) OR
          (kind='result_export' AND source_result_id IS NULL AND task_payload IS NOT NULL AND
            jsonb_typeof(task_payload)='object' AND
            (task_output IS NULL OR jsonb_typeof(task_output)='object')) OR
          (kind='response_spectrum' AND source_result_id IS NOT NULL AND task_payload IS NOT NULL
            AND jsonb_typeof(task_payload)='object' AND
            (task_output IS NULL OR ((task_output->>'version')
              IS NOT DISTINCT FROM 'fea-spectrum-output/1')) AND
            (state<>'succeeded' OR task_output IS NOT NULL)))""",
        """CREATE FUNCTION fea.spectrum_publication_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.kind='response_spectrum' AND NEW.state='succeeded' AND NOT EXISTS(
            SELECT 1 FROM fea.artifacts x JOIN fea.job_attempts a ON a.id=x.attempt_id
            WHERE x.id::text=NEW.task_output->'artifact'->>'artifact_id'
              AND x.job_id=NEW.id AND x.tenant_id=NEW.tenant_id AND x.project_id=NEW.project_id
              AND x.kind='result_manifest' AND x.format='json' AND x.state='published'
              AND x.checksum=NEW.task_output->'artifact'->>'checksum'
              AND x.byte_length::text=NEW.task_output->'artifact'->>'byte_length'
              AND a.id=OLD.active_attempt_id AND a.fencing_token=OLD.fencing_token
              AND a.state IN ('running','succeeded') AND a.lease_expires_at>clock_timestamp()
              AND a.deadline_at>clock_timestamp())
          THEN RAISE EXCEPTION 'fenced spectrum publication required' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        "CREATE TRIGGER spectrum_publication_guard BEFORE UPDATE ON fea.analysis_jobs "
        "FOR EACH ROW EXECUTE FUNCTION fea.spectrum_publication_guard()",
        """CREATE OR REPLACE FUNCTION fea.job_artifact_publication_guard()
        RETURNS trigger LANGUAGE plpgsql AS $$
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
                      AND NEW.format='json'))
                AND j.task_output->'artifact'->>'artifact_id'=NEW.id::text
                AND j.task_output->'artifact'->>'checksum'=NEW.checksum
                AND j.task_output->'artifact'->>'byte_length'=NEW.byte_length::text)))
          THEN RAISE EXCEPTION 'job artifact requires fenced publication'
            USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        """CREATE FUNCTION fea.spectrum_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.job_id
              AND j.kind='response_spectrum') AND NEW.state='published' AND NOT EXISTS(
            SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a ON a.job_id=j.id
            WHERE j.id=NEW.job_id AND j.state='succeeded' AND a.state='succeeded'
              AND a.id=NEW.attempt_id AND a.fencing_token=j.fencing_token
              AND a.lease_expires_at>clock_timestamp() AND a.deadline_at>clock_timestamp()
              AND j.task_output->'artifact'->>'artifact_id'=NEW.id::text)
          THEN RAISE EXCEPTION 'incomplete spectrum commit' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        "CREATE CONSTRAINT TRIGGER spectrum_commit_guard AFTER UPDATE ON fea.artifacts "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.spectrum_commit_guard()",
        """CREATE FUNCTION fea.spectrum_output_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.kind='response_spectrum' AND NEW.task_output IS NOT NULL AND NOT EXISTS(
            SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.id AND j.state='succeeded'
              AND j.task_output=NEW.task_output)
          THEN RAISE EXCEPTION 'partial spectrum output commit' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        "CREATE CONSTRAINT TRIGGER spectrum_output_commit_guard AFTER UPDATE ON fea.analysis_jobs "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION fea.spectrum_output_commit_guard()",
        """CREATE POLICY spectrum_source_live ON fea.artifacts AS RESTRICTIVE FOR SELECT USING(
          fea.is_queue_worker() OR NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j
            JOIN fea.result_tombstones t ON t.result_id=j.source_result_id
            WHERE j.id=artifacts.job_id AND j.kind='response_spectrum'))""",
    ):
        op.execute(sql)


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: spectrum publication is durable history")
