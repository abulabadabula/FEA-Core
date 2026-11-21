"""Modal-history jobs reuse modal parents, queue ownership and artifact storage."""

from alembic import op

revision = "0017_modal_history"
down_revision = "0016_spectrum_waiting"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""DO $$ DECLARE previous text; BEGIN
      SELECT pg_get_expr(conbin,conrelid) INTO STRICT previous FROM pg_constraint
       WHERE conrelid='fea.analysis_jobs'::regclass AND conname='ck_jobs_kind';
      ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind;
      EXECUTE 'ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK (('
        || previous || ') OR (kind=''modal_history'' AND source_result_id IS NOT NULL
        AND source_job_id IS NULL AND dependency_payload IS NULL AND task_payload IS NOT NULL
        AND (task_payload->>''version'') IS NOT DISTINCT FROM ''fea-history-task/1''
        AND (task_output IS NULL OR (task_output->>''version'') IS NOT DISTINCT FROM ''fea-history-output/1'')
        AND (state<>''succeeded'' OR task_output IS NOT NULL)))';
    END $$""")
    op.execute("""CREATE FUNCTION fea.guard_history_task() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.kind='modal_history' AND TG_OP='INSERT' THEN
        PERFORM pg_advisory_xact_lock(hashtextextended(NEW.source_result_id::text,0));
        IF NOT EXISTS(SELECT 1 FROM fea.result_sets r
          WHERE r.id=NEW.source_result_id
          AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
           IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
          AND r.payload->>'schema_version'='fea-modal-result-set/1'
          AND NEW.task_payload->>'source_result_id'=r.id::text
          AND NEW.task_payload->>'source_manifest_checksum'=r.payload->'manifest_artifact'->>'checksum'
          AND NEW.task_payload->>'source_raw_checksum'=r.payload->'raw_artifact'->>'checksum'
          AND NEW.task_payload->'query'->'modal'->>'input_hash'=
            r.payload->'header'->'normalization'->'quality'->>'input_hash'
          AND NEW.task_payload->'query'->'modal'->'input'=
            r.payload->'header'->'mass_evidence'->'input'
          AND NEW.task_payload->'query'->'settings'->'mass'=
            NEW.task_payload->'query'->'modal'->'input'->'mass'
          AND NEW.task_payload->'query'->'settings'->'modal'=
            NEW.task_payload->'query'->'modal'->'input'->'settings'
          AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
          AND NEW.wall_ms BETWEEN 1 AND 120000
          AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
          AND NEW.memory_mib BETWEEN 32 AND 2048 AND NEW.max_attempts=1
          AND NOT EXISTS(SELECT 1 FROM fea.result_tombstones t WHERE t.result_id=r.id))
        THEN RAISE EXCEPTION 'invalid modal history parent' USING ERRCODE='23514'; END IF;
      END IF;
      RETURN NEW;
    END $$""")
    op.execute("""CREATE TRIGGER a_history_task_guard BEFORE INSERT OR UPDATE
      ON fea.analysis_jobs FOR EACH ROW EXECUTE FUNCTION fea.guard_history_task()""")
    # Preserve current spectrum/export fencing verbatim, adding only the new kind.
    op.execute("""DO $$ DECLARE definition text; original text; BEGIN
      SELECT pg_get_functiondef('fea.job_artifact_publication_guard()'::regprocedure) INTO original;
      definition := replace(original, 'j.kind=''response_spectrum''',
        'j.kind IN (''response_spectrum'',''modal_history'')');
      IF definition=original THEN RAISE EXCEPTION 'publication guard shape differs'; END IF;
      EXECUTE definition;
    END $$""")
    for old, new in (
        ("spectrum_publication_guard", "history_publication_guard"),
        ("spectrum_commit_guard", "history_commit_guard"),
        ("spectrum_output_commit_guard", "history_output_commit_guard"),
    ):
        op.execute(f"""DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.{old}()'::regprocedure) INTO definition;
          definition := replace(replace(definition, 'fea.{old}', 'fea.{new}'),
            '''response_spectrum''', '''modal_history''');
          EXECUTE definition;
        END $$""")
    op.execute("""CREATE TRIGGER history_publication_guard BEFORE UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.history_publication_guard()""")
    op.execute("""CREATE CONSTRAINT TRIGGER history_commit_guard AFTER UPDATE ON fea.artifacts
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.history_commit_guard()""")
    op.execute("""CREATE CONSTRAINT TRIGGER history_output_commit_guard AFTER UPDATE ON fea.analysis_jobs
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.history_output_commit_guard()""")
    op.execute("""CREATE POLICY history_source_live ON fea.artifacts AS RESTRICTIVE FOR SELECT USING(
      fea.is_queue_worker() OR NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j
        JOIN fea.result_tombstones t ON t.result_id=j.source_result_id
        WHERE j.id=artifacts.job_id AND j.kind='modal_history'))""")


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: modal-history jobs are durable history")
