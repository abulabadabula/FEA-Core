-- Explicit operator step only after BOTH reviewed deployments are READY.
-- Run only if admission was accepting before this release; never unpause an existing hold.
DO $release$
BEGIN
    UPDATE fea.cloud_control SET accepting=true
      WHERE singleton AND NOT accepting AND free_profile='native-static-free-v2'
        AND approved_runtime_sha256='fe8361c59239284de938a077c450f44dcad461a21c4ad917e0c512833f206490'
        AND approved_snapshot='snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7'
        AND free_approval_expires_at>clock_timestamp()+interval '180 seconds'
        AND snapshot_expires_at>clock_timestamp()+interval '180 seconds';
    IF NOT FOUND THEN RAISE EXCEPTION 'Reviewed FEA runtime or existing approval unavailable'; END IF;
END $release$;
-- No counters, budgets, approvals/expiry or existing data are reset or extended.
