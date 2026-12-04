BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='20s';
DO $release$
DECLARE predicate text;
BEGIN
 predicate := pg_get_functiondef('fea.free_static_plan_valid(jsonb)'::regprocedure);
 IF (length(predicate)-length(replace(predicate,'469f5b75c747fa8f43b88eb9e1a0e0c0cfe7c74b79de7f2ab8957b4a449beec6','')))<>64 THEN
  RAISE EXCEPTION 'FEA modal predicate is not bound to the reviewed runtime'; END IF;
 UPDATE fea.cloud_control SET accepting=true,approved_pdelta_sha256='469f5b75c747fa8f43b88eb9e1a0e0c0cfe7c74b79de7f2ab8957b4a449beec6'
    WHERE singleton AND NOT accepting AND approved_pdelta_sha256 IS NULL AND free_profile='native-static-free-v2'
      AND approved_runtime_sha256='469f5b75c747fa8f43b88eb9e1a0e0c0cfe7c74b79de7f2ab8957b4a449beec6'
      AND approved_snapshot='snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7'
      AND free_approval_expires_at>clock_timestamp()+interval '180 seconds'
      AND snapshot_expires_at>clock_timestamp()+interval '180 seconds';
 IF NOT FOUND THEN RAISE EXCEPTION 'Reviewed FEA runtime or existing approval unavailable'; END IF;
END $release$;
COMMIT;
