-- Operator-only runtime fingerprint change. NOT executed by local development.
-- Require explicit manual-release authorization and free-tier preflight before application.
-- Pause admissions separately and allow existing tasks to finish first.
DO $release$
DECLARE c fea.cloud_control%ROWTYPE;
BEGIN
    PERFORM set_config('lock_timeout','5000ms',true);
    LOCK TABLE fea.analysis_jobs IN SHARE ROW EXCLUSIVE MODE;
    SELECT * INTO STRICT c FROM fea.cloud_control WHERE singleton FOR UPDATE;
    IF c.accepting OR c.free_profile IS DISTINCT FROM 'native-static-free-v2'
       OR c.approved_snapshot IS DISTINCT FROM 'snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7' THEN
        RAISE EXCEPTION 'FEA runtime update requires paused existing static profile';
    END IF;
    IF EXISTS (SELECT 1 FROM fea.analysis_jobs WHERE state NOT IN ('succeeded','failed','cancelled')) THEN
        RAISE EXCEPTION 'FEA tasks must finish before a runtime update';
    END IF;
    IF c.approved_runtime_sha256 IS NOT DISTINCT FROM '6a636dd7f2171aff4e52d9853ead5c623fae5654ad1dc5bff90bb6530743cf19' THEN RETURN; END IF;
    IF c.approved_runtime_sha256 IS DISTINCT FROM 'fa38465f7d4b30550922c4c1571189b287c9fa811de6d2fe411151340eab851d' THEN
        RAISE EXCEPTION 'Unexpected FEA runtime fingerprint; no record was changed';
    END IF;
    UPDATE fea.cloud_control SET approved_runtime_sha256='6a636dd7f2171aff4e52d9853ead5c623fae5654ad1dc5bff90bb6530743cf19' WHERE singleton;
END $release$;
-- Admission remains paused. No budgets, counters, approvals/expiry, data, Auth,
-- extensions, Cron, permissions, jobs, snapshots or storage objects are modified.
