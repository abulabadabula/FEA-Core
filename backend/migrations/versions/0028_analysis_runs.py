"""Durable bounded serial runs with independent existing job admissions."""

from alembic import op

revision = "0028_analysis_runs"
down_revision = "0027_material_static_diagnostics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE fea.analysis_runs(
        id UUID PRIMARY KEY, tenant_id UUID NOT NULL, project_id UUID NOT NULL,
        created_by UUID NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
        request JSONB NOT NULL, job_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
        paused BOOLEAN NOT NULL DEFAULT false, error_code VARCHAR(64),
        CHECK(jsonb_typeof(request)='object' AND octet_length(request::text)<=32768),
        CHECK(jsonb_typeof(job_ids)='array' AND jsonb_array_length(job_ids)<=5),
        FOREIGN KEY(tenant_id,project_id) REFERENCES fea.projects(tenant_id,id),
        FOREIGN KEY(tenant_id,created_by) REFERENCES fea.memberships(tenant_id,user_id))""")
    op.execute("CREATE INDEX analysis_runs_jobs ON fea.analysis_runs USING gin(job_ids)")
    op.execute("ALTER TABLE fea.analysis_runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE fea.analysis_runs FORCE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON fea.analysis_runs FROM PUBLIC")
    op.execute("""CREATE POLICY run_read ON fea.analysis_runs FOR SELECT USING(
        fea.is_queue_worker() OR
        fea.can_project(tenant_id,project_id,'results:read'))""")
    for operation in ("INSERT", "UPDATE"):
        predicate = """created_by::text=current_setting('fea.principal_id',true)
            AND fea.can_project(tenant_id,project_id,'analysis:submit')"""
        clause = (
            f"USING({predicate}) WITH CHECK({predicate})"
            if operation == "UPDATE"
            else f"WITH CHECK({predicate})"
        )
        op.execute(
            f"CREATE POLICY run_{operation.lower()} ON fea.analysis_runs FOR {operation} {clause}"
        )
    op.execute("""CREATE POLICY run_worker_pause ON fea.analysis_runs FOR UPDATE
        USING(fea.is_queue_worker()) WITH CHECK(fea.is_queue_worker() AND paused)""")
    op.execute("""CREATE FUNCTION fea.guard_analysis_run() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE i integer; j fea.analysis_jobs%ROWTYPE; entry jsonb;
    BEGIN
      IF TG_OP='UPDATE' AND (
        ROW(NEW.id,NEW.tenant_id,NEW.project_id,NEW.created_by,NEW.created_at,NEW.request)
          IS DISTINCT FROM
            ROW(OLD.id,OLD.tenant_id,OLD.project_id,OLD.created_by,OLD.created_at,OLD.request)
        OR jsonb_array_length(NEW.job_ids)<jsonb_array_length(OLD.job_ids)
        OR NOT NEW.job_ids @> OLD.job_ids)
      THEN RAISE EXCEPTION 'run intentions are immutable' USING ERRCODE='23514'; END IF;
      IF TG_OP='UPDATE' AND fea.is_queue_worker() AND NEW.job_ids IS DISTINCT FROM OLD.job_ids
      THEN RAISE EXCEPTION 'worker may only pause runs' USING ERRCODE='23514'; END IF;
      IF NEW.request->>'run_id'<>NEW.id::text OR
         jsonb_array_length(NEW.request->'entries') NOT BETWEEN 1 AND 5 OR
         jsonb_array_length(NEW.job_ids)>jsonb_array_length(NEW.request->'entries')
      THEN RAISE EXCEPTION 'invalid run bounds' USING ERRCODE='23514'; END IF;
      FOR i IN 0..jsonb_array_length(NEW.job_ids)-1 LOOP
        entry:=NEW.request->'entries'->i;
        SELECT * INTO j FROM fea.analysis_jobs WHERE id=(NEW.job_ids->>i)::uuid;
        IF NOT FOUND OR j.tenant_id<>NEW.tenant_id OR j.project_id<>NEW.project_id
          OR j.created_by<>NEW.created_by OR j.kind<>'analysis'
          OR j.revision_id::text<>NEW.request->>'revision_id'
          OR j.plan_id::text<>entry->>'plan_id' OR j.plan_hash<>entry->>'expected_plan_hash'
          OR j.key_hash<>'sha256:' ||
            encode(sha256(convert_to(entry->>'idempotency_key','UTF8')),'hex')
        THEN RAISE EXCEPTION 'run job lineage differs' USING ERRCODE='23514'; END IF;
        IF i>0 AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs
            WHERE id=(NEW.job_ids->>(i-1))::uuid AND state='succeeded')
        THEN RAISE EXCEPTION 'previous run task incomplete' USING ERRCODE='23514'; END IF;
        IF TG_OP='UPDATE' AND i<jsonb_array_length(OLD.job_ids) AND
            NEW.job_ids->>i IS DISTINCT FROM OLD.job_ids->>i
        THEN RAISE EXCEPTION 'run task order is immutable' USING ERRCODE='23514'; END IF;
      END LOOP;
      RETURN NEW;
    END $$""")
    op.execute("""CREATE TRIGGER run_guard BEFORE INSERT OR UPDATE ON fea.analysis_runs
        FOR EACH ROW EXECUTE FUNCTION fea.guard_analysis_run()""")
    # Cover the interval after publication and before the successor is admitted.
    # Model unlock must not delete the last visible result of a still-authorized run.
    op.execute("""CREATE FUNCTION fea.guard_run_result_delete() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
      IF EXISTS(
        SELECT 1 FROM fea.analysis_runs run
        JOIN fea.result_sets result ON result.id=NEW.result_id
        WHERE run.tenant_id=NEW.tenant_id AND run.project_id=NEW.project_id
          AND run.job_ids @> jsonb_build_array(result.job_id::text) AND NOT run.paused
          AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs failed
            WHERE run.job_ids @> jsonb_build_array(failed.id::text)
              AND failed.state IN ('failed','cancelled'))
          AND (jsonb_array_length(run.job_ids)<jsonb_array_length(run.request->'entries')
            OR EXISTS(SELECT 1 FROM fea.analysis_jobs j
              WHERE run.job_ids @> jsonb_build_array(j.id::text)
                AND j.state NOT IN ('succeeded','failed','cancelled')))
      ) THEN RAISE EXCEPTION 'pause the active run before deleting results'
        USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")
    op.execute("""CREATE TRIGGER run_result_delete_guard BEFORE INSERT ON fea.result_tombstones
        FOR EACH ROW EXECUTE FUNCTION fea.guard_run_result_delete()""")


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: preserve run and task audit history")
