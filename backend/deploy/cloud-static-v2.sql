-- Reviewed additive spatial-static migration. Installation does NOT activate v2.
-- No Auth, existing models/results, extensions, Cron, counter reset or budget increases.
ALTER TABLE fea.cloud_control ADD COLUMN IF NOT EXISTS approved_runtime_sha256 text;

CREATE OR REPLACE FUNCTION fea.free_static_plan_valid(payload jsonb) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
 SELECT coalesce((SELECT
    payload->'request'->>'kind'='linear_static'
    AND (payload->'execution'->'budgets'->>'wall_time_seconds')::numeric<=30
    AND (payload->'execution'->'budgets'->>'memory_mib')::numeric<=512
    AND CASE WHEN c.free_profile='native2d-free-v1' THEN
        payload->'solver'->>'engine'='native-2d'
        AND (payload->'execution'->'budgets'->>'max_dofs')::integer<=300
      WHEN c.free_profile='native-static-free-v2' THEN
        payload->'solver'->>'engine' IN ('native-2d','native-3d','native-shell-3d','native-connected-3d')
        AND jsonb_array_length(payload->'request'->'case_ids')=1
        AND (payload->'execution'->'settings'->'postprocessing'->>'max_field_rows')::integer<=20000
        AND (payload->'execution'->'budgets'->>'max_dofs')::integer
            <=CASE WHEN payload->'solver'->>'engine'='native-2d' THEN 300 ELSE 6000 END
        AND jsonb_array_length(coalesce(payload->'execution'->'settings'->'postprocessing'->'combinations','[]'::jsonb))=0
        AND jsonb_array_length(coalesce(payload->'execution'->'settings'->'postprocessing'->'envelopes','[]'::jsonb))=0
        AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(payload->'execution'->'settings'->'solver_options') o
            WHERE payload->'solver'->>'engine'<>'native-2d' AND o->>'name'='member_stations'
              AND (o->>'value')::integer NOT BETWEEN 2 AND 3)
      ELSE false END
    FROM fea.cloud_control c WHERE singleton),false)
$$;
REVOKE ALL ON FUNCTION fea.free_static_plan_valid(jsonb) FROM PUBLIC;

CREATE OR REPLACE FUNCTION fea.free_cloud_profile_valid(snapshot text DEFAULT NULL) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
    SELECT coalesce((SELECT (c.free_profile='native2d-free-v1' OR (c.free_profile='native-static-free-v2' AND c.approved_runtime_sha256 ~ '^[a-f0-9]{64}$')) AND c.approved_snapshot ~ '^snap_[A-Za-z0-9]+$'
        AND (snapshot IS NULL OR snapshot=c.approved_snapshot)
        AND c.free_approved_at<=clock_timestamp()
        AND c.free_approval_expires_at>clock_timestamp()
        AND c.free_approval_expires_at<=c.free_approved_at+interval '30 days'
        AND (c.snapshot_expires_at IS NULL OR c.snapshot_expires_at>clock_timestamp()+interval '180 seconds')
        FROM fea.cloud_control c WHERE singleton),false)
$$;
REVOKE ALL ON FUNCTION fea.free_cloud_profile_valid(text) FROM PUBLIC;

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
    IF candidate.kind <> 'analysis' OR candidate.wall_ms > 30000 OR candidate.memory_mib > 512
       OR NOT fea.free_static_plan_valid(payload)
       OR EXISTS(SELECT 1 FROM fea.model_revisions r WHERE r.id=candidate.revision_id
           AND r.tenant_id=candidate.tenant_id AND r.project_id=candidate.project_id
           AND (jsonb_array_length(r.canonical_json->'nodes')>1000
                OR jsonb_array_length(r.canonical_json->'elements')>2000)) THEN
        RAISE EXCEPTION USING ERRCODE='FQ003', MESSAGE='Cloud static plan exceeds reviewed scope';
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
REVOKE ALL ON FUNCTION fea.cloud_admit(uuid) FROM PUBLIC;

-- Only this new entrypoint binds a v2 attempt to the exact reviewed runtime package.
CREATE OR REPLACE FUNCTION fea.free_cloud_reserve_runtime_attempt(attempt uuid,snapshot text,runtime_hash text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
DECLARE c fea.cloud_control%ROWTYPE; payload jsonb;
BEGIN
    SELECT * INTO STRICT c FROM fea.cloud_control WHERE singleton;
    IF c.free_profile='native-static-free-v2' AND
       (runtime_hash IS NULL OR runtime_hash IS DISTINCT FROM c.approved_runtime_sha256) THEN
        RAISE EXCEPTION USING ERRCODE='FQ204', MESSAGE='Reviewed runtime package required';
    END IF;
    SELECT p.payload INTO payload FROM fea.job_attempts a
      JOIN fea.analysis_jobs j ON j.id=a.job_id
      JOIN fea.analysis_plans p ON p.id=j.plan_id AND p.tenant_id=j.tenant_id AND p.project_id=j.project_id
      WHERE a.id=attempt;
    IF NOT fea.free_static_plan_valid(payload) THEN
        RAISE EXCEPTION USING ERRCODE='FQ003', MESSAGE='Cloud static execution scope changed';
    END IF;
    -- Existing atomic allocation, lease, fencing and orphan checks are retained unchanged.
    PERFORM fea.free_cloud_reserve_attempt(attempt,snapshot);
END $$;
REVOKE ALL ON FUNCTION fea.free_cloud_reserve_runtime_attempt(uuid,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fea.free_cloud_reserve_runtime_attempt(uuid,text,text) TO fea_core_worker;

CREATE OR REPLACE FUNCTION fea.free_cloud_status() RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
    SELECT jsonb_build_object('profile',c.free_profile,'profile_valid',fea.free_cloud_profile_valid(),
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
REVOKE ALL ON FUNCTION fea.free_cloud_status() FROM PUBLIC;


GRANT EXECUTE ON FUNCTION fea.free_cloud_status() TO fea_core_api;
