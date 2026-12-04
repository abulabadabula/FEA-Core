-- Add controlled admission for one bounded 3D EB P-Delta case. Installation is inert.
BEGIN;
ALTER TABLE fea.cloud_control ADD COLUMN IF NOT EXISTS approved_pdelta_sha256 text;

CREATE TABLE IF NOT EXISTS fea.pdelta_result_tombstones (
    job_id uuid PRIMARY KEY REFERENCES fea.analysis_jobs(id),
    tenant_id uuid NOT NULL,
    project_id uuid NOT NULL,
    deleted_by uuid NOT NULL,
    deleted_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
ALTER TABLE fea.pdelta_result_tombstones ENABLE ROW LEVEL SECURITY;
ALTER TABLE fea.pdelta_result_tombstones FORCE ROW LEVEL SECURITY;
REVOKE ALL ON fea.pdelta_result_tombstones FROM PUBLIC;
GRANT SELECT, INSERT ON fea.pdelta_result_tombstones TO fea_core_api;
DROP POLICY IF EXISTS pdelta_tombstone_read ON fea.pdelta_result_tombstones;
CREATE POLICY pdelta_tombstone_read ON fea.pdelta_result_tombstones FOR SELECT
    USING (fea.can_project(tenant_id,project_id,'results:read')
        OR fea.can_project(tenant_id,project_id,'project:manage'));
DROP POLICY IF EXISTS pdelta_tombstone_insert ON fea.pdelta_result_tombstones;
CREATE POLICY pdelta_tombstone_insert ON fea.pdelta_result_tombstones FOR INSERT
    WITH CHECK (deleted_by=fea.context_principal() AND fea.can_project(tenant_id,project_id,'project:manage')
        AND EXISTS (SELECT FROM fea.analysis_jobs j WHERE j.id=pdelta_result_tombstones.job_id
            AND j.tenant_id=pdelta_result_tombstones.tenant_id AND j.project_id=pdelta_result_tombstones.project_id
            AND j.kind='p_delta' AND j.state='succeeded'));

-- Retain the immutable job receipt and hide deleted result data at the artifact boundary.
CREATE OR REPLACE FUNCTION fea.pdelta_artifact_visible(job uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
    SELECT NOT EXISTS(SELECT FROM fea.pdelta_result_tombstones t WHERE t.job_id=job
        AND (fea.can_project(t.tenant_id,t.project_id,'results:read')
             OR fea.can_project(t.tenant_id,t.project_id,'project:manage')
             OR fea.can_project(t.tenant_id,t.project_id,'analysis:submit')))
$$;
REVOKE ALL ON FUNCTION fea.pdelta_artifact_visible(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fea.pdelta_artifact_visible(uuid) TO fea_core_api,fea_core_worker;
DROP POLICY IF EXISTS pdelta_artifact_not_deleted ON fea.artifacts;
CREATE POLICY pdelta_artifact_not_deleted ON fea.artifacts AS RESTRICTIVE FOR SELECT
    USING (fea.is_queue_worker() OR job_id IS NULL OR fea.pdelta_artifact_visible(job_id));

CREATE OR REPLACE FUNCTION fea.free_cloud_pdelta_enabled() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
    SELECT coalesce((SELECT free_profile='native-static-free-v2'
        AND approved_pdelta_sha256 ~ '^[a-f0-9]{64}$'
        AND approved_pdelta_sha256=approved_runtime_sha256
        FROM fea.cloud_control WHERE singleton),false)
$$;
REVOKE ALL ON FUNCTION fea.free_cloud_pdelta_enabled() FROM PUBLIC;

CREATE OR REPLACE FUNCTION fea.free_cloud_job_valid(j fea.analysis_jobs, p jsonb) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
    SELECT CASE WHEN j.kind='analysis' THEN fea.free_static_plan_valid(p)
        WHEN j.kind='p_delta' THEN coalesce(
            fea.free_cloud_pdelta_enabled()
            AND fea.free_static_plan_valid(p)
            AND p->'request'->>'kind'='linear_static'
            AND p->'solver'->>'engine' IN ('native-3d','native-connected-3d')
            AND p->'execution'->'settings'->'compiler'->>'constraint_policy'='spatial_rigid_3d'
            AND NOT EXISTS (
                SELECT FROM jsonb_array_elements(p->'execution'->'settings'->'compiler'->'prescribed_displacements') d
                WHERE (d->>'value')::numeric IS DISTINCT FROM 0::numeric)
            AND j.task_payload->>'version'='fea-pdelta-task/1'
            AND j.task_payload->>'source_plan_id'=j.plan_id::text
            AND j.task_payload->>'source_plan_hash'=p->>'plan_hash'
            AND j.task_payload->>'revision_id'=j.revision_id::text
            AND j.task_payload->>'revision_id'=p->>'revision_id'
            AND j.task_payload->>'compiled_hash'=p->'execution'->>'compiled_hash'
            AND j.task_payload->>'runtime_source_hash' ~ '^sha256:[a-f0-9]{64}$'
            AND j.task_payload->'settings'->>'formulation'='iterated_initial_force_eb/1'
            AND j.task_payload->'settings'->'case_ids'=p->'request'->'case_ids'
            AND jsonb_array_length(j.task_payload->'settings'->'case_ids')=1
            AND (j.task_payload->'settings'->>'max_reduced_dofs')::integer BETWEEN 1 AND 600
            AND (j.task_payload->'settings'->>'load_steps')::integer BETWEEN 1 AND 100
            AND (j.task_payload->'settings'->>'max_iterations')::integer BETWEEN 2 AND 100
            AND (j.task_payload->'settings'->>'load_steps')::numeric *
                (j.task_payload->'settings'->>'max_iterations')::numeric <=1200
            AND j.wall_ms=ceil((j.task_payload->>'wall_time_seconds')::numeric*1000)
            AND j.wall_ms BETWEEN 1 AND 30000
            AND j.memory_mib=(j.task_payload->>'memory_mib')::integer
            AND j.memory_mib BETWEEN 32 AND 512
            AND j.max_attempts=1
            AND EXISTS (
                SELECT FROM fea.model_revisions r
                WHERE r.id=j.revision_id AND r.tenant_id=j.tenant_id AND r.project_id=j.project_id
                  AND octet_length(r.source_bytes)<=1048576
                  AND r.canonical_json->>'dimension'='3'
                  AND jsonb_array_length(r.canonical_json->'nodes') BETWEEN 1 AND 1000
                  AND jsonb_array_length(r.canonical_json->'elements') BETWEEN 1 AND 2000
                  AND NOT EXISTS (
                    SELECT FROM jsonb_array_elements(r.canonical_json->'elements') e
                    WHERE e->>'kind' IS DISTINCT FROM 'frame3d'
                       OR e->>'formulation' IS DISTINCT FROM 'euler_bernoulli')
            ),false)
        ELSE false END
$$;
REVOKE ALL ON FUNCTION fea.free_cloud_job_valid(fea.analysis_jobs,jsonb) FROM PUBLIC;


CREATE OR REPLACE FUNCTION fea.cloud_admit(job uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea AS $$
DECLARE
    control fea.cloud_control%ROWTYPE;
    candidate fea.analysis_jobs%ROWTYPE;
    payload jsonb;
    today date := (clock_timestamp() AT TIME ZONE 'UTC')::date;
    month_start date := date_trunc('month', clock_timestamp() AT TIME ZONE 'UTC')::date;
    zero_id uuid := '00000000-0000-0000-0000-000000000000';
BEGIN
    -- The API UoW sets these transaction-local identity/scope values after revalidation.
    SELECT * INTO candidate FROM fea.analysis_jobs j WHERE j.id=job
      AND j.tenant_id=NULLIF(current_setting('fea.tenant_id',true),'')::uuid
      AND j.project_id=NULLIF(current_setting('fea.project_id',true),'')::uuid
      AND j.created_by=NULLIF(current_setting('fea.principal_id',true),'')::uuid
      FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='Cloud job scope denied';
    END IF;
    IF EXISTS(SELECT 1 FROM fea.cloud_outbox WHERE job_id=job AND generation=1) THEN
        RETURN;
    END IF;
    SELECT * INTO STRICT control FROM fea.cloud_control WHERE singleton;
    IF NOT control.accepting THEN
        RAISE EXCEPTION USING ERRCODE='FQ002', MESSAGE='Cloud admission paused';
    END IF;
    SELECT p.payload INTO payload FROM fea.analysis_plans p
        WHERE p.id=candidate.plan_id AND p.tenant_id=candidate.tenant_id
          AND p.project_id=candidate.project_id;
    IF candidate.wall_ms > 30000 OR candidate.memory_mib > 512
       OR NOT fea.free_cloud_job_valid(candidate,payload)
       OR EXISTS(SELECT 1 FROM fea.model_revisions r WHERE r.id=candidate.revision_id
           AND r.tenant_id=candidate.tenant_id AND r.project_id=candidate.project_id
           AND (jsonb_array_length(r.canonical_json->'nodes')>1000
                OR jsonb_array_length(r.canonical_json->'elements')>2000)) THEN
        RAISE EXCEPTION USING ERRCODE='FQ003', MESSAGE='Cloud analysis exceeds reviewed scope';
    END IF;
    -- Fixed global-day -> global-month -> account lock order. Failure rolls back
    -- admission counters, the new job, its ordinary reservations and its outbox row.
    INSERT INTO fea.cloud_admissions VALUES(today,'day',zero_id,0) ON CONFLICT DO NOTHING;
    UPDATE fea.cloud_admissions SET count=count+1
        WHERE period=today AND scope='day' AND principal_id=zero_id AND count<control.daily_limit;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE='FQ001', MESSAGE='Cloud daily quota exhausted';
    END IF;
    INSERT INTO fea.cloud_admissions VALUES(month_start,'month',zero_id,0) ON CONFLICT DO NOTHING;
    UPDATE fea.cloud_admissions SET count=count+1
        WHERE period=month_start AND scope='month' AND principal_id=zero_id
          AND count<control.monthly_limit;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE='FQ001', MESSAGE='Cloud monthly quota exhausted';
    END IF;
    INSERT INTO fea.cloud_admissions VALUES(today,'account',candidate.created_by,0)
        ON CONFLICT DO NOTHING;
    UPDATE fea.cloud_admissions SET count=count+1
        WHERE period=today AND scope='account' AND principal_id=candidate.created_by
          AND count<control.account_daily_limit;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE='FQ001', MESSAGE='Cloud account quota exhausted';
    END IF;
    INSERT INTO fea.cloud_outbox(job_id,generation,next_send_at)
        VALUES(job,1,candidate.available_at);
END;
$$;

CREATE OR REPLACE FUNCTION fea.free_cloud_reserve_attempt(attempt uuid,snapshot text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
DECLARE caller name := coalesce(nullif(current_setting('role'),'none'),session_user)::name;
BEGIN
    IF NOT pg_has_role(caller,'fea_queue_worker','MEMBER') THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='Dedicated FEA worker required';
    END IF;
    IF NOT fea.free_cloud_profile_valid(snapshot) OR NOT (SELECT accepting FROM fea.cloud_control WHERE singleton) THEN
        RAISE EXCEPTION USING ERRCODE='FQ202', MESSAGE='Free compute approval missing, expired or different';
    END IF;
    -- Recheck the live fenced attempt immediately before a provider create call.
    IF NOT EXISTS(SELECT 1 FROM fea.job_attempts a JOIN fea.analysis_jobs j ON j.id=a.job_id
        JOIN fea.cloud_observations o ON o.singleton
        WHERE a.id=attempt AND a.state='running' AND a.lease_expires_at>clock_timestamp()
          AND j.active_attempt_id=a.id AND j.state='running' AND j.kind IN ('analysis','p_delta')
          AND a.fencing_token=j.fencing_token AND o.sandbox_attempt=a.id
          AND o.sandbox_hold_until>clock_timestamp()
          AND EXISTS(SELECT 1 FROM fea.cloud_outbox b WHERE b.job_id=j.id AND b.generation=1)) THEN
        RAISE EXCEPTION USING ERRCODE='FQ203', MESSAGE='No live admitted FEA attempt';
    END IF;
    PERFORM fea.free_cloud_allocate('attempt:'||attempt::text,'attempt',attempt);
END $$;

CREATE OR REPLACE FUNCTION fea.free_cloud_consume(job uuid,generation integer,snapshot text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
DECLARE caller name := coalesce(nullif(current_setting('role'),'none'),session_user)::name;
        month_start date;
BEGIN
    IF NOT pg_has_role(caller,'fea_queue_worker','MEMBER') THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='Dedicated FEA worker required';
    END IF;
    IF NOT fea.free_cloud_profile_valid(snapshot) OR NOT (SELECT accepting FROM fea.cloud_control WHERE singleton) THEN
        RAISE EXCEPTION USING ERRCODE='FQ202', MESSAGE='Free compute profile unavailable';
    END IF;
    IF NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.cloud_outbox o ON o.job_id=j.id
        JOIN fea.analysis_plans p ON p.id=j.plan_id AND p.tenant_id=j.tenant_id AND p.project_id=j.project_id
        WHERE j.id=job AND j.state IN ('queued','retry_wait') AND fea.free_cloud_job_valid(j,p.payload)
          AND o.generation=$2 AND $2=j.attempt_count+1 AND j.attempt_count<j.max_attempts
          AND j.available_at<=clock_timestamp()) THEN RETURN false; END IF;
    PERFORM pg_advisory_xact_lock(761904138226);
    month_start := date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date;
    INSERT INTO fea.free_cloud_usage(period) VALUES(month_start) ON CONFLICT DO NOTHING;
    UPDATE fea.free_cloud_usage SET consumers=consumers+1 WHERE period=month_start AND consumers<600;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE='FQ201', MESSAGE='FEA consumer invocation budget exhausted';
    END IF;
    RETURN true;
END $$;

CREATE OR REPLACE FUNCTION fea.free_cloud_submission_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
BEGIN
    IF session_user='fea_core_api' OR current_setting('role')='fea_core_api'
       OR current_setting('fea.free_tier_guard',true)='on' THEN
        IF NEW.kind NOT IN ('analysis','p_delta') OR NEW.wall_ms>30000 OR NEW.memory_mib>512
           OR NOT fea.free_cloud_profile_valid() OR NOT (SELECT accepting FROM fea.cloud_control WHERE singleton)
           OR NOT EXISTS(SELECT 1 FROM fea.cloud_outbox o WHERE o.job_id=NEW.id AND o.generation=1) THEN
            RAISE EXCEPTION USING ERRCODE='FQ104', MESSAGE='Only admitted free cloud analysis may commit';
        END IF;
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION fea.free_cloud_reserve_runtime_attempt(attempt uuid,snapshot text,runtime_hash text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
DECLARE c fea.cloud_control%ROWTYPE; valid boolean;
BEGIN
    SELECT * INTO STRICT c FROM fea.cloud_control WHERE singleton;
    IF c.free_profile='native-static-free-v2' AND
       (runtime_hash IS NULL OR runtime_hash IS DISTINCT FROM c.approved_runtime_sha256) THEN
        RAISE EXCEPTION USING ERRCODE='FQ204', MESSAGE='Reviewed runtime package required';
    END IF;
    SELECT fea.free_cloud_job_valid(j,p.payload) INTO valid FROM fea.job_attempts a
      JOIN fea.analysis_jobs j ON j.id=a.job_id
      JOIN fea.analysis_plans p ON p.id=j.plan_id AND p.tenant_id=j.tenant_id AND p.project_id=j.project_id
      WHERE a.id=attempt;
    IF valid IS DISTINCT FROM true THEN
        RAISE EXCEPTION USING ERRCODE='FQ003', MESSAGE='Cloud execution scope changed';
    END IF;
    -- Existing atomic allocation, lease, fencing and orphan checks are retained unchanged.
    PERFORM fea.free_cloud_reserve_attempt(attempt,snapshot);
END $$;

CREATE OR REPLACE FUNCTION fea.free_cloud_status() RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
    SELECT jsonb_build_object('profile',c.free_profile,'profile_valid',fea.free_cloud_profile_valid(),
      'pdelta',fea.free_cloud_pdelta_enabled(),
      'accepting',c.accepting,'resource_available',
        coalesce(u.creations,0)<90 AND coalesce(u.cpu_seconds,0)+75<=7200
        AND coalesce(u.memory_gb_seconds,0)+240<=108000 AND coalesce(u.consumers,0)<600,
      'limits',jsonb_build_object('account_day',c.account_daily_limit,'global_day',c.daily_limit,'global_month',c.monthly_limit,'attempts',3,'dofs',CASE WHEN c.free_profile='native-static-free-v2' THEN 6000 ELSE 300 END,'nodes',1000,'elements',2000,'case_count',1,'wall_seconds',30,'output_bytes',1048576),
      'remaining',jsonb_build_object('global_day',greatest(0,c.daily_limit-coalesce((SELECT count FROM fea.cloud_admissions
          WHERE period=(clock_timestamp() AT TIME ZONE 'UTC')::date AND scope='day' AND principal_id='00000000-0000-0000-0000-000000000000'),0)),
        'global_month',greatest(0,c.monthly_limit-coalesce((SELECT count FROM fea.cloud_admissions WHERE period=date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date
          AND scope='month' AND principal_id='00000000-0000-0000-0000-000000000000'),0)),
        'account_day',CASE WHEN nullif(current_setting('fea.principal_id',true),'') IS NULL THEN NULL ELSE greatest(0,c.account_daily_limit-coalesce((SELECT count FROM fea.cloud_admissions
          WHERE period=(clock_timestamp() AT TIME ZONE 'UTC')::date AND scope='account' AND principal_id=nullif(current_setting('fea.principal_id',true),'')::uuid),0)) END,
        'vm_creations',greatest(0,90-coalesce(u.creations,0))))
    FROM fea.cloud_control c LEFT JOIN fea.free_cloud_usage u ON u.period=date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date
    WHERE c.singleton
$$;

COMMIT;
