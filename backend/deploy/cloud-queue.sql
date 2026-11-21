-- Additive, explicitly invoked cloud extension. No triggers on existing tables.
-- Windows does not reference these objects. Apply after the ordinary Alembic head.
CREATE TABLE IF NOT EXISTS fea.cloud_control (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    accepting boolean NOT NULL DEFAULT false,
    daily_limit integer NOT NULL DEFAULT 3 CHECK (daily_limit BETWEEN 1 AND 3),
    account_daily_limit integer NOT NULL DEFAULT 2 CHECK (account_daily_limit BETWEEN 1 AND 2),
    monthly_limit integer NOT NULL DEFAULT 30 CHECK (monthly_limit BETWEEN 1 AND 30),
    version text NOT NULL DEFAULT 'fea-cloud-queue/1'
);
INSERT INTO fea.cloud_control(singleton) VALUES(true) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS fea.cloud_admissions (
    period date NOT NULL,
    scope text NOT NULL CHECK (scope IN ('day','month','account')),
    principal_id uuid NOT NULL,
    count integer NOT NULL DEFAULT 0 CHECK (count >= 0),
    PRIMARY KEY (period, scope, principal_id)
);

CREATE TABLE IF NOT EXISTS fea.cloud_outbox (
    job_id uuid NOT NULL REFERENCES fea.analysis_jobs(id),
    generation integer NOT NULL CHECK (generation BETWEEN 1 AND 3),
    send_count integer NOT NULL DEFAULT 0 CHECK (send_count BETWEEN 0 AND 8),
    next_send_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (job_id, generation)
);
CREATE INDEX IF NOT EXISTS ix_cloud_outbox_due ON fea.cloud_outbox(next_send_at);
ALTER TABLE fea.cloud_control ENABLE ROW LEVEL SECURITY;
ALTER TABLE fea.cloud_control FORCE ROW LEVEL SECURITY;
ALTER TABLE fea.cloud_admissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE fea.cloud_admissions FORCE ROW LEVEL SECURITY;
ALTER TABLE fea.cloud_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE fea.cloud_outbox FORCE ROW LEVEL SECURITY;
REVOKE ALL ON fea.cloud_control,fea.cloud_admissions,fea.cloud_outbox FROM PUBLIC;
DROP POLICY IF EXISTS cloud_control_worker ON fea.cloud_control;
CREATE POLICY cloud_control_worker ON fea.cloud_control FOR SELECT
    USING (fea.is_queue_worker());
DROP POLICY IF EXISTS cloud_outbox_worker ON fea.cloud_outbox;
CREATE POLICY cloud_outbox_worker ON fea.cloud_outbox FOR ALL
    USING (fea.is_queue_worker()) WITH CHECK (fea.is_queue_worker());
-- Counters have no runtime policy or grant. Only this explicit admission function writes them.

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
       OR payload->'solver'->>'engine' IS DISTINCT FROM 'native-2d'
       OR payload->'request'->>'kind' IS DISTINCT FROM 'linear_static'
       OR COALESCE((payload->'execution'->'budgets'->>'max_dofs')::integer, 1000000) > 300
    THEN
        RAISE EXCEPTION USING ERRCODE='FQ003', MESSAGE='Cloud plan unsupported';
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
