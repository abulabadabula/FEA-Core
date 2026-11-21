-- Additive operational evidence for the dedicated FEA cloud path only.
-- No existing business, Auth, storage or Cron objects are changed.
CREATE TABLE IF NOT EXISTS fea.cloud_observations (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    compensated_at timestamptz,
    queue_protocol text,
    queue_verified_at timestamptz,
    sandbox_attempt uuid,
    sandbox_hold_until timestamptz
);
INSERT INTO fea.cloud_observations(singleton) VALUES(true) ON CONFLICT DO NOTHING;
ALTER TABLE fea.cloud_observations ENABLE ROW LEVEL SECURITY;
ALTER TABLE fea.cloud_observations FORCE ROW LEVEL SECURITY;
REVOKE ALL ON fea.cloud_observations FROM PUBLIC;
DO $$ BEGIN
    IF NOT EXISTS(SELECT 1 FROM pg_policies WHERE schemaname='fea'
                  AND tablename='cloud_observations' AND policyname='cloud_observations_worker') THEN
        CREATE POLICY cloud_observations_worker ON fea.cloud_observations FOR ALL
            USING (fea.is_queue_worker()) WITH CHECK (fea.is_queue_worker());
    END IF;
END $$;
GRANT SELECT,UPDATE(sandbox_attempt,sandbox_hold_until) ON fea.cloud_observations TO fea_core_worker;

CREATE OR REPLACE FUNCTION fea.cloud_note_compensation() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,fea AS $$
BEGIN
    IF NOT fea.is_queue_worker() THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='Dedicated worker required';
    END IF;
    UPDATE fea.cloud_observations SET compensated_at=clock_timestamp() WHERE singleton;
END;
$$;
REVOKE ALL ON FUNCTION fea.cloud_note_compensation() FROM PUBLIC;

CREATE OR REPLACE FUNCTION fea.cloud_readiness() RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea AS $$
    SELECT jsonb_build_object(
        'accepting',c.accepting,
        'scheduler',COALESCE(o.compensated_at>clock_timestamp()-interval '6 minutes',false),
        'queue',COALESCE(o.queue_protocol='fea-core-native-worker-v1/1'
            AND o.queue_verified_at>clock_timestamp()-interval '7 days',false))
    FROM fea.cloud_control c JOIN fea.cloud_observations o USING(singleton)
    WHERE c.singleton;
$$;
REVOKE ALL ON FUNCTION fea.cloud_readiness() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fea.cloud_note_compensation() TO fea_core_worker;
GRANT EXECUTE ON FUNCTION fea.cloud_readiness() TO fea_core_api;
