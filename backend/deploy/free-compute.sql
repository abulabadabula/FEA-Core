-- Reviewed free-only cloud computation add-on. No Cron, extension, Auth or business deletion.
ALTER TABLE fea.cloud_control ADD COLUMN IF NOT EXISTS free_profile text NOT NULL DEFAULT 'native2d-free-v1';
ALTER TABLE fea.cloud_control ADD COLUMN IF NOT EXISTS approved_snapshot text;
ALTER TABLE fea.cloud_control ADD COLUMN IF NOT EXISTS snapshot_expires_at timestamptz;
ALTER TABLE fea.cloud_control ADD COLUMN IF NOT EXISTS free_approved_at timestamptz;
ALTER TABLE fea.cloud_control ADD COLUMN IF NOT EXISTS free_approval_expires_at timestamptz;
CREATE TABLE IF NOT EXISTS fea.free_cloud_usage (
    period date PRIMARY KEY,
    creations integer NOT NULL DEFAULT 0 CHECK(creations BETWEEN 0 AND 90),
    builds integer NOT NULL DEFAULT 0 CHECK(builds BETWEEN 0 AND 2),
    cpu_seconds integer NOT NULL DEFAULT 0 CHECK(cpu_seconds BETWEEN 0 AND 7200),
    memory_gb_seconds bigint NOT NULL DEFAULT 0 CHECK(memory_gb_seconds BETWEEN 0 AND 108000),
    consumers integer NOT NULL DEFAULT 0 CHECK(consumers BETWEEN 0 AND 600)
);
CREATE TABLE IF NOT EXISTS fea.free_cloud_allocations (
    allocation_key text PRIMARY KEY,
    kind text NOT NULL CHECK(kind IN ('attempt','build')),
    period date NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    attempt_id uuid UNIQUE REFERENCES fea.job_attempts(id),
    snapshot_reserved_bytes bigint NOT NULL DEFAULT 0 CHECK(snapshot_reserved_bytes BETWEEN 0 AND 1500000000)
);
ALTER TABLE fea.free_cloud_usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE fea.free_cloud_usage FORCE ROW LEVEL SECURITY;
ALTER TABLE fea.free_cloud_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE fea.free_cloud_allocations FORCE ROW LEVEL SECURITY;
REVOKE ALL ON fea.free_cloud_usage,fea.free_cloud_allocations FROM PUBLIC;

CREATE OR REPLACE FUNCTION fea.free_cloud_profile_valid(snapshot text DEFAULT NULL) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
    SELECT coalesce((SELECT c.free_profile='native2d-free-v1' AND c.approved_snapshot ~ '^snap_[A-Za-z0-9]+$'
        AND (snapshot IS NULL OR snapshot=c.approved_snapshot)
        AND c.free_approved_at<=clock_timestamp()
        AND c.free_approval_expires_at>clock_timestamp()
        AND c.free_approval_expires_at<=c.free_approved_at+interval '30 days'
        AND (c.snapshot_expires_at IS NULL OR c.snapshot_expires_at>clock_timestamp()+interval '180 seconds')
        FROM fea.cloud_control c WHERE singleton),false)
$$;
REVOKE ALL ON FUNCTION fea.free_cloud_profile_valid(text) FROM PUBLIC;

-- Only two trusted, bounded entry points call this private helper. No runtime EXECUTE grant.
CREATE OR REPLACE FUNCTION fea.free_cloud_allocate(k text, kind_value text, attempt uuid DEFAULT NULL) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
DECLARE month_start date; cpu integer; memory_gb integer;
BEGIN
    IF kind_value NOT IN ('attempt','build') OR kind_value IS NULL OR k IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='Invalid FEA allocation';
    END IF;
    PERFORM pg_advisory_xact_lock(761904138226);
    month_start := date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date;
    IF EXISTS(SELECT 1 FROM fea.free_cloud_allocations WHERE allocation_key=k) THEN
        RAISE EXCEPTION USING ERRCODE='FQ203', MESSAGE='Allocation already reserved; never recreate it';
    END IF;
    cpu := CASE WHEN kind_value='build' THEN 300 ELSE 75 END;
    memory_gb := CASE WHEN kind_value='build' THEN 600 ELSE 240 END;
    IF kind_value='build' AND
       1905789386+coalesce((SELECT sum(snapshot_reserved_bytes) FROM fea.free_cloud_allocations),0)+1500000000>5000000000 THEN
        RAISE EXCEPTION USING ERRCODE='FQ201', MESSAGE='FEA snapshot lifetime allocation exhausted';
    END IF;
    INSERT INTO fea.free_cloud_usage(period) VALUES(month_start) ON CONFLICT DO NOTHING;
    UPDATE fea.free_cloud_usage SET creations=creations+1,cpu_seconds=cpu_seconds+cpu,
        memory_gb_seconds=memory_gb_seconds+memory_gb,
        builds=builds+CASE WHEN kind_value='build' THEN 1 ELSE 0 END
      WHERE period=month_start AND creations<90 AND cpu_seconds+cpu<=7200
        AND memory_gb_seconds+memory_gb<=108000 AND (kind_value<>'build' OR builds<2);
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE='FQ201', MESSAGE='FEA monthly compute reservation exhausted';
    END IF;
    INSERT INTO fea.free_cloud_allocations(allocation_key,kind,period,attempt_id,snapshot_reserved_bytes)
      VALUES(k,kind_value,month_start,attempt,CASE WHEN kind_value='build' THEN 1500000000 ELSE 0 END);
END $$;
REVOKE ALL ON FUNCTION fea.free_cloud_allocate(text,text,uuid) FROM PUBLIC;

-- Operator-owned only. This authorizes one dependency-image build, never a test task.
CREATE OR REPLACE FUNCTION fea.free_cloud_reserve_build(build_key text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
BEGIN
    IF build_key IS NULL OR build_key !~ '^[a-f0-9]{64}$' THEN
        RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='Pinned wheel hash required';
    END IF;
    PERFORM fea.free_cloud_allocate('build:'||build_key,'build',NULL);
END $$;
REVOKE ALL ON FUNCTION fea.free_cloud_reserve_build(text) FROM PUBLIC;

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
          AND j.active_attempt_id=a.id AND j.state='running' AND j.kind='analysis'
          AND a.fencing_token=j.fencing_token AND o.sandbox_attempt=a.id
          AND o.sandbox_hold_until>clock_timestamp()
          AND EXISTS(SELECT 1 FROM fea.cloud_outbox b WHERE b.job_id=j.id AND b.generation=1)) THEN
        RAISE EXCEPTION USING ERRCODE='FQ203', MESSAGE='No live admitted FEA attempt';
    END IF;
    PERFORM fea.free_cloud_allocate('attempt:'||attempt::text,'attempt',attempt);
END $$;
REVOKE ALL ON FUNCTION fea.free_cloud_reserve_attempt(uuid,text) FROM PUBLIC;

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
        WHERE j.id=job AND j.state IN ('queued','retry_wait') AND j.kind='analysis'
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
REVOKE ALL ON FUNCTION fea.free_cloud_consume(uuid,integer,text) FROM PUBLIC;

-- Caller identity is already revalidated and installed transaction-locally by the API UoW.
CREATE OR REPLACE FUNCTION fea.free_cloud_delivery(job uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
DECLARE j fea.analysis_jobs%ROWTYPE; ordinal integer; send_round integer;
BEGIN
    SELECT * INTO j FROM fea.analysis_jobs WHERE id=job
      AND tenant_id=nullif(current_setting('fea.tenant_id',true),'')::uuid
      AND project_id=nullif(current_setting('fea.project_id',true),'')::uuid
      AND created_by=nullif(current_setting('fea.principal_id',true),'')::uuid;
    IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='Own FEA job required'; END IF;
    IF NOT (SELECT accepting FROM fea.cloud_control WHERE singleton) OR NOT fea.free_cloud_profile_valid() THEN
        RAISE EXCEPTION USING ERRCODE='FQ002', MESSAGE='Free cloud admission paused';
    END IF;
    IF j.state NOT IN ('queued','retry_wait') OR j.attempt_count>=j.max_attempts
       OR j.available_at>clock_timestamp() THEN RETURN NULL; END IF;
    IF NOT EXISTS(SELECT 1 FROM fea.cloud_outbox WHERE job_id=job AND generation=1) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='Admitted job required';
    END IF;
    ordinal := j.attempt_count+1;
    INSERT INTO fea.cloud_outbox(job_id,generation,next_send_at) VALUES(job,ordinal,j.available_at)
      ON CONFLICT DO NOTHING;
    UPDATE fea.cloud_outbox SET send_count=send_count+1,next_send_at=clock_timestamp()+interval '60 seconds'
      WHERE job_id=job AND generation=ordinal AND send_count<8 AND next_send_at<=clock_timestamp()
      RETURNING send_count INTO send_round;
    IF NOT FOUND THEN RETURN NULL; END IF;
    RETURN jsonb_build_object('generation',ordinal,'round',send_round);
END $$;
REVOKE ALL ON FUNCTION fea.free_cloud_delivery(uuid) FROM PUBLIC;

-- A cloud insert cannot commit without same-transaction quota admission/outbox.
CREATE OR REPLACE FUNCTION fea.free_cloud_submission_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
BEGIN
    IF session_user='fea_core_api' OR current_setting('role')='fea_core_api'
       OR current_setting('fea.free_tier_guard',true)='on' THEN
        IF NEW.kind<>'analysis' OR NEW.wall_ms>30000 OR NEW.memory_mib>512
           OR NOT fea.free_cloud_profile_valid() OR NOT (SELECT accepting FROM fea.cloud_control WHERE singleton)
           OR NOT EXISTS(SELECT 1 FROM fea.cloud_outbox o WHERE o.job_id=NEW.id AND o.generation=1) THEN
            RAISE EXCEPTION USING ERRCODE='FQ104', MESSAGE='Only admitted free cloud analysis may commit';
        END IF;
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION fea.free_cloud_submission_guard() FROM PUBLIC;
DROP TRIGGER IF EXISTS fea_free_cloud_submission_v1 ON fea.analysis_jobs;
CREATE CONSTRAINT TRIGGER fea_free_cloud_submission_v1 AFTER INSERT ON fea.analysis_jobs
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.free_cloud_submission_guard();

CREATE OR REPLACE FUNCTION fea.free_cloud_status() RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
    SELECT jsonb_build_object('profile','native2d-free-v1','profile_valid',fea.free_cloud_profile_valid(),
      'accepting',c.accepting,'resource_available',
        coalesce(u.creations,0)<90 AND coalesce(u.cpu_seconds,0)+75<=7200
        AND coalesce(u.memory_gb_seconds,0)+240<=108000 AND coalesce(u.consumers,0)<600,
      'limits',jsonb_build_object('account_day',c.account_daily_limit,'global_day',c.daily_limit,'global_month',c.monthly_limit,'attempts',3,'dofs',300,'wall_seconds',30,'output_bytes',1048576),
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

DO $$ DECLARE caller text; BEGIN
    FOREACH caller IN ARRAY ARRAY['anon','authenticated','service_role','fea_core_api','fea_core_worker'] LOOP
      IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=caller) THEN
        EXECUTE format('REVOKE ALL ON fea.free_cloud_usage,fea.free_cloud_allocations FROM %I',caller);
        EXECUTE format('REVOKE ALL ON FUNCTION fea.free_cloud_profile_valid(text),fea.free_cloud_allocate(text,text,uuid),'
          'fea.free_cloud_reserve_build(text),fea.free_cloud_reserve_attempt(uuid,text),fea.free_cloud_consume(uuid,integer,text),'
          'fea.free_cloud_delivery(uuid),fea.free_cloud_submission_guard(),fea.free_cloud_status() FROM %I',caller);
      END IF;
    END LOOP;
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='fea_core_api') THEN
      GRANT EXECUTE ON FUNCTION fea.free_cloud_delivery(uuid),fea.free_cloud_status() TO fea_core_api;
    END IF;
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='fea_core_worker') THEN
      GRANT EXECUTE ON FUNCTION fea.free_cloud_reserve_attempt(uuid,text),fea.free_cloud_consume(uuid,integer,text) TO fea_core_worker;
    END IF;
END $$;
