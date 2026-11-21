"""Immutable spectrum queue parents; publication remains closed until fenced wiring."""

from alembic import op

revision = "0013_spectrum_tasks"
down_revision = "0012_result_exports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for statement in (
        "ALTER TABLE fea.analysis_jobs ADD COLUMN source_result_id UUID",
        """ALTER TABLE fea.analysis_jobs ADD CONSTRAINT fk_spectrum_parent
          FOREIGN KEY(tenant_id,project_id,source_result_id)
          REFERENCES fea.result_sets(tenant_id,project_id,id)""",
        "ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind",
        """ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK(
          (kind='analysis' AND task_payload IS NULL AND task_output IS NULL
            AND source_result_id IS NULL) OR
          (kind='result_export' AND source_result_id IS NULL AND task_payload IS NOT NULL AND
            jsonb_typeof(task_payload)='object' AND (task_output IS NULL OR
            jsonb_typeof(task_output)='object')) OR
          (kind='response_spectrum' AND source_result_id IS NOT NULL
            AND task_payload IS NOT NULL AND
            jsonb_typeof(task_payload)='object' AND task_output IS NULL AND state<>'succeeded'))""",
        """CREATE FUNCTION fea.guard_spectrum_task() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='UPDATE' AND NEW.source_result_id IS DISTINCT FROM OLD.source_result_id
          THEN RAISE EXCEPTION 'immutable spectrum parent' USING ERRCODE='23514'; END IF;
          IF NEW.kind='response_spectrum' AND TG_OP='INSERT' THEN
            PERFORM pg_advisory_xact_lock(hashtextextended(NEW.source_result_id::text,0));
            IF NOT EXISTS(SELECT 1 FROM fea.result_sets r WHERE r.id=NEW.source_result_id
              AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
                IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
              AND r.payload->>'schema_version'='fea-modal-result-set/1'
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
        "CREATE TRIGGER a_spectrum_task_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs "
        "FOR EACH ROW EXECUTE FUNCTION fea.guard_spectrum_task()",
        """CREATE FUNCTION fea.retain_spectrum_parent() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          PERFORM pg_advisory_xact_lock(hashtextextended(NEW.result_id::text,0));
          IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.source_result_id=NEW.result_id
              AND j.state IN ('queued','running','retry_wait','cancel_requested'))
          THEN RAISE EXCEPTION 'live spectrum dependency' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$""",
        "CREATE TRIGGER spectrum_parent_retention BEFORE INSERT ON fea.result_tombstones "
        "FOR EACH ROW EXECUTE FUNCTION fea.retain_spectrum_parent()",
    ):
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: spectrum tasks are durable history")
