"""Separate immutable scalar direct failure traces from successful task output."""

from alembic import op

revision = "0023_direct_diagnostics"
down_revision = "0022_direct_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE fea.analysis_jobs ADD COLUMN task_diagnostic jsonb")
    op.execute("""ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_direct_diagnostic CHECK (
      task_diagnostic IS NULL OR (kind='direct_history' AND state='failed' AND task_output IS NULL
      AND jsonb_typeof(task_diagnostic)='object' AND octet_length(task_diagnostic::text)<=65536))""")
    op.execute("""CREATE FUNCTION fea.direct_diagnostic_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE previous jsonb;
    BEGIN
      IF TG_OP='UPDATE' THEN
        previous := OLD.task_diagnostic;
        IF previous IS NOT NULL AND NEW.task_diagnostic IS DISTINCT FROM previous THEN
          RAISE EXCEPTION 'direct failure trace is immutable' USING ERRCODE='23514';
        END IF;
      END IF;
      IF NEW.task_diagnostic IS NOT NULL AND NEW.task_diagnostic IS DISTINCT FROM previous
         AND NOT fea.is_queue_worker() THEN
        RAISE EXCEPTION 'direct trace requires fenced worker' USING ERRCODE='23514';
      END IF;
      RETURN NEW;
    END $$""")
    op.execute("""CREATE TRIGGER direct_diagnostic_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.direct_diagnostic_guard()""")
    op.execute("""CREATE FUNCTION fea.direct_diagnostic_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.id AND j.task_diagnostic IS NOT NULL)
         AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a
           ON a.id=(j.task_diagnostic->>'attempt_id')::uuid
           AND ROW(a.tenant_id,a.project_id,a.job_id,a.fencing_token)
             IS NOT DISTINCT FROM ROW(j.tenant_id,j.project_id,j.id,j.fencing_token)
           WHERE j.id=NEW.id AND j.kind='direct_history' AND j.state='failed' AND a.state='failed'
           AND j.task_output IS NULL AND j.task_diagnostic->'report'->>'version'='fea-direct-failure/1'
           AND j.task_diagnostic->'report'->>'revision_id'=j.revision_id::text
           AND j.task_diagnostic->'report'->>'compiled_hash'=j.task_payload->>'compiled_hash'
           AND j.task_diagnostic->'report'->>'runtime_source_hash'=j.task_payload->>'runtime_source_hash'
           AND j.task_diagnostic->'report'->'diagnostic'->>'error_code'=j.error_code
           AND j.task_diagnostic->'report'->'diagnostic'->>'state_policy'='uncommitted_trial_discarded')
      THEN RAISE EXCEPTION 'direct failure trace lineage differs' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")
    op.execute("""CREATE CONSTRAINT TRIGGER direct_diagnostic_commit_guard AFTER INSERT OR UPDATE ON fea.analysis_jobs
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.direct_diagnostic_commit_guard()""")


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: direct diagnostics are immutable history")
