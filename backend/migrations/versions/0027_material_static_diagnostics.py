"""Extend existing immutable fenced diagnostics to bounded material-static failures."""

from alembic import op

revision = "0027_material_static_diagnostics"
down_revision = "0026_axial_diagnostics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_direct_diagnostic")
    op.execute("""ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_direct_diagnostic CHECK (
      task_diagnostic IS NULL OR (kind IN ('direct_history','p_delta','unilateral_axial','material_static') AND state='failed' AND task_output IS NULL
      AND jsonb_typeof(task_diagnostic)='object' AND octet_length(task_diagnostic::text)<=65536))""")
    op.execute("""CREATE OR REPLACE FUNCTION fea.direct_diagnostic_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.id AND j.task_diagnostic IS NOT NULL)
         AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a
           ON a.id=(j.task_diagnostic->>'attempt_id')::uuid
           AND ROW(a.tenant_id,a.project_id,a.job_id,a.fencing_token)
             IS NOT DISTINCT FROM ROW(j.tenant_id,j.project_id,j.id,j.fencing_token)
           WHERE j.id=NEW.id AND j.kind IN ('direct_history','p_delta','unilateral_axial','material_static') AND j.state='failed' AND a.state='failed'
           AND j.task_output IS NULL AND ((j.kind='direct_history' AND j.task_diagnostic->'report'->>'version'='fea-direct-failure/1')
             OR (j.kind='p_delta' AND j.task_diagnostic->'report'->>'version'='fea-pdelta-failure/1')
             OR (j.kind='unilateral_axial' AND j.task_diagnostic->'report'->>'version'='fea-axial-failure/1')
             OR (j.kind='material_static' AND j.task_diagnostic->'report'->>'version'='fea-material-static-failure/1'))
           AND j.task_diagnostic->'report'->>'revision_id'=j.revision_id::text
           AND j.task_diagnostic->'report'->>'compiled_hash'=j.task_payload->>'compiled_hash'
           AND j.task_diagnostic->'report'->>'runtime_source_hash'=j.task_payload->>'runtime_source_hash'
           AND j.task_diagnostic->'report'->'diagnostic'->>'error_code'=j.error_code
           AND j.task_diagnostic->'report'->'diagnostic'->>'state_policy'='uncommitted_trial_discarded')
      THEN RAISE EXCEPTION 'direct failure trace lineage differs' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: failure diagnostics are immutable history")
