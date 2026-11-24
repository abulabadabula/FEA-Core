-- Only after both reviewed manual deployments are READY. Never a health/solve test.
DO $release$
BEGIN
    UPDATE fea.cloud_control SET accepting=true
      WHERE singleton AND free_profile='native-static-free-v2'
        AND approved_runtime_sha256='fa38465f7d4b30550922c4c1571189b287c9fa811de6d2fe411151340eab851d'
        AND approved_snapshot='snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7'
        AND free_approval_expires_at>clock_timestamp()+interval '180 seconds'
        AND snapshot_expires_at>clock_timestamp()+interval '180 seconds';
    IF NOT FOUND THEN RAISE EXCEPTION 'Reviewed FEA static release is not available'; END IF;
END $release$;
