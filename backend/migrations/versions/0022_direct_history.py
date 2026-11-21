"""Distinct fixed-geometry direct nonlinear history tasks on the shared durable queue."""

from alembic import op

revision = "0022_direct_history"
down_revision = "0021_layered_material"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""DO $$ DECLARE previous text; BEGIN
      SELECT pg_get_expr(conbin,conrelid) INTO STRICT previous FROM pg_constraint
       WHERE conrelid='fea.analysis_jobs'::regclass AND conname='ck_jobs_kind';
      ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind;
      EXECUTE 'ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK (('
        || previous || ') OR (kind=''direct_history'' AND source_result_id IS NULL
        AND source_job_id IS NULL AND dependency_payload IS NULL AND task_payload IS NOT NULL
        AND (task_payload->>''version'') IS NOT DISTINCT FROM ''fea-direct-task/1''
        AND (task_output IS NULL OR (task_output->>''version'') IS NOT DISTINCT FROM ''fea-direct-output/1'')
        AND (state<>''succeeded'' OR task_output IS NOT NULL)))';
    END $$""")
    op.execute("""CREATE FUNCTION fea.guard_direct_history_task() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.kind='direct_history' AND TG_OP='INSERT' AND NOT EXISTS(
        SELECT 1 FROM fea.analysis_plans p WHERE p.id=NEW.plan_id
        AND ROW(p.tenant_id,p.project_id,p.revision_id,p.plan_hash)
          IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_hash)
        AND p.payload->'request'->>'kind'='linear_static'
        AND p.payload->'solver'->>'engine' LIKE 'native-%'
        AND p.payload->'execution'->'settings'->'compiler'->>'constraint_policy'='spatial_rigid_3d'
        AND coalesce(p.payload->'execution'->'mesh','null'::jsonb)='null'::jsonb
        AND NEW.task_payload->'definition'->>'material_policy'='fixed_geometry_bilinear_hinge_dynamics'
        AND NEW.task_payload->'definition'->>'initial_state'='zero_displacement_zero_velocity_unstrained'
        AND NEW.task_payload->'definition'->>'line_search'='armijo_20_halvings_fixed_time_step'
        AND coalesce(NEW.task_payload->'definition'->'settings'->'constitutive'->'shells','[]'::jsonb)='[]'::jsonb
        AND NEW.task_payload->>'source_plan_id'=p.id::text
        AND NEW.task_payload->>'source_plan_hash'=p.plan_hash
        AND NEW.task_payload->>'revision_id'=p.revision_id::text
        AND NEW.task_payload->>'compiled_hash'=p.payload->'execution'->>'compiled_hash'
        AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
        AND NEW.wall_ms BETWEEN 1 AND 120000
        AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
        AND NEW.memory_mib BETWEEN 32 AND 2048 AND NEW.max_attempts=1)
      THEN RAISE EXCEPTION 'invalid direct-history input plan' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")
    op.execute("""CREATE TRIGGER a_direct_history_task_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.guard_direct_history_task()""")
    op.execute("""DO $$ DECLARE definition text; original text; BEGIN
      SELECT pg_get_functiondef('fea.job_artifact_publication_guard()'::regprocedure) INTO original;
      definition := replace(original, 'j.kind IN (''response_spectrum'',''modal_history'',''p_delta'',''unilateral_axial'',''material_static'')',
        'j.kind IN (''response_spectrum'',''modal_history'',''p_delta'',''unilateral_axial'',''material_static'',''direct_history'')');
      IF definition=original THEN RAISE EXCEPTION 'publication guard shape differs'; END IF;
      EXECUTE definition;
    END $$""")
    for old, new in (
        ("material_static_publication_guard", "direct_history_publication_guard"),
        ("material_static_commit_guard", "direct_history_commit_guard"),
        ("material_static_output_commit_guard", "direct_history_output_commit_guard"),
    ):
        op.execute(f"""DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.{old}()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.{old}', 'fea.{new}'),
            '''material_static''', '''direct_history''');
        END $$""")
    op.execute("""CREATE TRIGGER direct_history_publication_guard BEFORE UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.direct_history_publication_guard()""")
    op.execute("""CREATE CONSTRAINT TRIGGER direct_history_commit_guard AFTER UPDATE ON fea.artifacts
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.direct_history_commit_guard()""")
    op.execute("""CREATE CONSTRAINT TRIGGER direct_history_output_commit_guard AFTER UPDATE ON fea.analysis_jobs
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.direct_history_output_commit_guard()""")


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: direct-history tasks are durable history")
