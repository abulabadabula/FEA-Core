-- FEA-only additive free-tier controls. No extension/Cron/Auth changes or business deletion.
-- Operator installs after local tests and review of docs/FREE-TIER-SQL-AUDIT.zh-CN.md.
CREATE TABLE IF NOT EXISTS fea.free_tier_usage (
    category text NOT NULL,
    subject uuid NOT NULL,
    window_start timestamptz NOT NULL,
    used bigint NOT NULL CHECK (used >= 0),
    PRIMARY KEY (category, subject)
);
ALTER TABLE fea.free_tier_usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE fea.free_tier_usage FORCE ROW LEVEL SECURITY;
REVOKE ALL ON fea.free_tier_usage FROM PUBLIC;

-- Private helper: a fixed row per category/FEA identity, not one row per request.
CREATE OR REPLACE FUNCTION fea.free_tier_take(k text, who uuid, period timestamptz,
                                            amount bigint, ceiling bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
DECLARE actual bigint;
BEGIN
    IF amount <= 0 OR ceiling <= 0 OR who IS NULL OR period IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='Invalid free-tier reservation';
    END IF;
    INSERT INTO fea.free_tier_usage AS u(category,subject,window_start,used)
      VALUES(k,who,period,amount)
      ON CONFLICT(category,subject) DO UPDATE SET
        window_start=EXCLUDED.window_start,
        used=CASE WHEN u.window_start=EXCLUDED.window_start THEN u.used+EXCLUDED.used
                  ELSE EXCLUDED.used END
      RETURNING used INTO actual;
    IF actual > ceiling THEN
        RAISE EXCEPTION USING ERRCODE='FQ101', MESSAGE='FEA free-tier request quota reached';
    END IF;
END $$;
REVOKE ALL ON FUNCTION fea.free_tier_take(text,uuid,timestamptz,bigint,bigint) FROM PUBLIC;

CREATE OR REPLACE FUNCTION fea.free_tier_api(who uuid, operation text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
DECLARE
    zero_id constant uuid := '00000000-0000-0000-0000-000000000000';
    stamp timestamptz;
    minute_start timestamptz;
    day_start timestamptz;
    month_start timestamptz;
BEGIN
    IF who IS NULL OR operation NOT IN ('read','write','heavy') THEN
        RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='Invalid free-tier operation';
    END IF;
    IF NOT EXISTS(SELECT 1 FROM fea.users WHERE id=who) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='Unknown FEA identity';
    END IF;
    -- One short global lock establishes a consistent update order across all instances.
    PERFORM pg_advisory_xact_lock(761904138224);
    stamp := clock_timestamp();
    minute_start := date_trunc('minute',stamp AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
    day_start := date_trunc('day',stamp AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
    month_start := date_trunc('month',stamp AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
    PERFORM fea.free_tier_take('api_minute',zero_id,minute_start,1,120);
    PERFORM fea.free_tier_take('api_day',zero_id,day_start,1,
        CASE WHEN operation='read' THEN 3000 ELSE 2400 END);
    PERFORM fea.free_tier_take('api_month',zero_id,month_start,1,
        CASE WHEN operation='read' THEN 100000 ELSE 80000 END);
    PERFORM fea.free_tier_take('identity_' || CASE WHEN operation='write' THEN 'write' ELSE 'read' END,
        who,minute_start,1,CASE WHEN operation='write' THEN 6 ELSE 30 END);
    IF operation='heavy' THEN
        PERFORM fea.free_tier_take('identity_heavy',who,minute_start,1,6);
    END IF;
END $$;
REVOKE ALL ON FUNCTION fea.free_tier_api(uuid,text) FROM PUBLIC;

CREATE OR REPLACE FUNCTION fea.free_tier_storage(operation text, amount bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
DECLARE
    zero_id constant uuid := '00000000-0000-0000-0000-000000000000';
    period timestamptz;
    present bigint;
    reserved bigint;
BEGIN
    IF amount NOT BETWEEN 1 AND 1048576 OR operation NOT IN ('read','upload') THEN
        RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='Invalid storage reservation';
    END IF;
    PERFORM pg_advisory_xact_lock(761904138224);
    period := date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
    IF operation='read' THEN
        -- Precharge the maximum possible read, including failures; never refund on client input.
        PERFORM fea.free_tier_take('object_egress',zero_id,period,amount,1500000000);
    ELSE
        -- Fixed bucket only. No caller-selected table, bucket, SQL or secret.
        SELECT coalesce(sum((metadata->>'size')::bigint),0) INTO present
          FROM storage.objects WHERE bucket_id='fea-core-artifacts';
        SELECT used INTO reserved FROM fea.free_tier_usage
          WHERE category='object_upload_total' AND subject=zero_id;
        IF greatest(present,coalesce(reserved,0))+amount > 209715200 THEN
            RAISE EXCEPTION USING ERRCODE='FQ102', MESSAGE='FEA private storage capacity reached';
        END IF;
        INSERT INTO fea.free_tier_usage(category,subject,window_start,used)
          VALUES('object_upload_total',zero_id,'1970-01-01',present+amount)
          ON CONFLICT(category,subject) DO UPDATE SET
            used=greatest(fea.free_tier_usage.used,present)+amount;
    END IF;
END $$;
REVOKE ALL ON FUNCTION fea.free_tier_storage(text,bigint) FROM PUBLIC;

CREATE OR REPLACE FUNCTION fea.free_tier_write_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
DECLARE
    total bigint;
    month_start timestamptz := date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
BEGIN
    -- Existing Windows/local installations do not opt into this cloud-only add-on.
    IF session_user <> 'fea_core_api' AND current_setting('role') <> 'fea_core_api'
       AND current_setting('fea.free_tier_guard',true) IS DISTINCT FROM 'on' THEN
        RETURN NEW;
    END IF;
    IF TG_TABLE_NAME='analysis_jobs' THEN
        IF TG_OP='INSERT' AND current_setting('fea.cloud_submission',true) IS DISTINCT FROM 'native2d-free-v1' THEN
            RAISE EXCEPTION USING ERRCODE='FQ104', MESSAGE='FEA cloud background tasks disabled';
        END IF;
        RETURN NEW; -- Existing cancellation/state transitions remain possible.
    END IF;
    PERFORM pg_advisory_xact_lock(761904138224);
    SELECT coalesce(sum(pg_total_relation_size(c.oid)),0) INTO total
      FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='fea' AND c.relkind IN ('r','m');
    IF total + pg_column_size(NEW)::bigint*2+8192 > 157286400
       OR pg_database_size(current_database()) + pg_column_size(NEW)::bigint*2+8192 > 419430400 THEN
        RAISE EXCEPTION USING ERRCODE='FQ102', MESSAGE='FEA database capacity reached';
    END IF;
    IF TG_TABLE_NAME='projects' AND TG_OP='INSERT' THEN
        IF (SELECT count(*) FROM fea.projects WHERE created_by=NEW.created_by AND deleted_at IS NULL) >= 10 THEN
            RAISE EXCEPTION USING ERRCODE='FQ102', MESSAGE='FEA active project limit reached';
        END IF;
    ELSIF TG_TABLE_NAME='model_revisions' AND TG_OP='INSERT' THEN
        IF octet_length(NEW.source_bytes) > 1048576 THEN
            RAISE EXCEPTION USING ERRCODE='FQ102', MESSAGE='FEA source input exceeds 1 MiB';
        END IF;
        PERFORM fea.free_tier_take('revision_global','00000000-0000-0000-0000-000000000000',month_start,1,500);
        PERFORM fea.free_tier_take('revision_identity',NEW.created_by,month_start,1,200);
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION fea.free_tier_write_guard() FROM PUBLIC;

-- Only new, uniquely named FEA triggers. Reinstallation replaces only these triggers.
DO $$ DECLARE target text; grantee text; BEGIN
    FOREACH target IN ARRAY ARRAY['projects','models','model_branches','model_drafts',
                                  'model_revisions','analysis_plans','artifacts','analysis_jobs'] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS fea_free_tier_guard_v1 ON fea.%I',target);
        EXECUTE format('CREATE TRIGGER fea_free_tier_guard_v1 BEFORE INSERT OR UPDATE ON fea.%I '
                       'FOR EACH ROW EXECUTE FUNCTION fea.free_tier_write_guard()',target);
    END LOOP;
    IF to_regclass('fea.project_tool_checks') IS NOT NULL THEN
        DROP TRIGGER IF EXISTS fea_free_tier_guard_v1 ON fea.project_tool_checks;
        CREATE TRIGGER fea_free_tier_guard_v1 BEFORE INSERT ON fea.project_tool_checks
            FOR EACH ROW EXECUTE FUNCTION fea.free_tier_write_guard();
    END IF;
    FOREACH grantee IN ARRAY ARRAY['anon','authenticated','service_role','fea_core_api','fea_core_worker'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=grantee) THEN
            EXECUTE format('REVOKE ALL ON fea.free_tier_usage FROM %I',grantee);
            EXECUTE format('REVOKE ALL ON FUNCTION fea.free_tier_take(text,uuid,timestamptz,bigint,bigint),'
                'fea.free_tier_api(uuid,text),fea.free_tier_storage(text,bigint),fea.free_tier_write_guard() FROM %I',grantee);
        END IF;
    END LOOP;
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='fea_core_api') THEN
        GRANT EXECUTE ON FUNCTION fea.free_tier_api(uuid,text),fea.free_tier_storage(text,bigint) TO fea_core_api;
    END IF;
END $$;
