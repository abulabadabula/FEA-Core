-- Explicit operator step only after BOTH reviewed deployments are READY.
-- Run only if admission was accepting before this release; never unpause an existing hold.
DO $release$
BEGIN
    UPDATE fea.cloud_control SET accepting=true
      WHERE singleton AND NOT accepting AND free_profile='native-static-free-v2'
        AND approved_runtime_sha256='2c1595cacebe19abdfa1826de68556570b935a8e164a8a68e95c923ec4e48a6e'
        AND approved_snapshot='snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7'
        AND free_approval_expires_at>clock_timestamp()+interval '180 seconds'
        AND snapshot_expires_at>clock_timestamp()+interval '180 seconds';
    IF NOT FOUND THEN RAISE EXCEPTION 'Reviewed FEA runtime or existing approval unavailable'; END IF;
END $release$;
-- No counters, budgets, approvals/expiry or existing data are reset or extended.
