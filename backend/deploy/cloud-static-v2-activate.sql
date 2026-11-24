-- Operator-only reviewed release activation. No job/data/counter reset or expiry extension.
DO $release$
DECLARE c fea.cloud_control%ROWTYPE;
BEGIN
    PERFORM set_config('lock_timeout','5000ms',true);
    -- Serialize against submissions so the no-pending-job check cannot race an INSERT.
    LOCK TABLE fea.analysis_jobs IN SHARE ROW EXCLUSIVE MODE;
    IF EXISTS(SELECT 1 FROM fea.analysis_jobs WHERE state NOT IN ('succeeded','failed','cancelled')) THEN
        RAISE EXCEPTION 'FEA release requires existing tasks to finish; no task was modified';
    END IF;
    SELECT * INTO STRICT c FROM fea.cloud_control WHERE singleton FOR UPDATE;
    IF c.approved_snapshot IS DISTINCT FROM 'snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7'
       OR c.free_approved_at IS NULL OR c.free_approved_at>clock_timestamp()
       OR c.free_approval_expires_at IS NULL OR c.free_approval_expires_at<=clock_timestamp()+interval '180 seconds'
       OR c.free_approval_expires_at>c.free_approved_at+interval '30 days'
       OR c.snapshot_expires_at IS NULL OR c.snapshot_expires_at<=clock_timestamp()+interval '180 seconds' THEN
        RAISE EXCEPTION 'Existing FEA dependency approval is unavailable; no expiry was extended';
    END IF;
    UPDATE fea.cloud_control SET accepting=false,free_profile='native-static-free-v2',
        approved_runtime_sha256='fa38465f7d4b30550922c4c1571189b287c9fa811de6d2fe411151340eab851d'
        WHERE singleton;
    REVOKE ALL ON FUNCTION fea.free_cloud_reserve_attempt(uuid,text) FROM fea_core_worker;
END $release$;
