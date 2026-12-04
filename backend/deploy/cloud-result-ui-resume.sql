-- Manual release after the frontend and backend are live on the reviewed revision.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='20s';
DO $release$
DECLARE
 predicate text;
 new_runtime constant text := '931438ce283abb31263b33101a110ae1efb0fdb82db4675f88943899ebcb1c4e';
BEGIN
 PERFORM 1 FROM fea.cloud_control WHERE singleton FOR UPDATE;
 predicate := pg_get_functiondef('fea.free_static_plan_valid(jsonb)'::regprocedure);
 IF length(predicate)-length(replace(predicate,new_runtime,''))<>length(new_runtime)
 OR (SELECT array_agg(version_num::text) FROM fea.alembic_version) IS DISTINCT FROM ARRAY['0028_analysis_runs'] THEN
  RAISE EXCEPTION 'FEA schema or modal predicate differs from the reviewed runtime';
 END IF;
 UPDATE fea.cloud_control SET accepting=true,approved_pdelta_sha256=new_runtime
    WHERE singleton AND NOT accepting AND approved_pdelta_sha256 IS NULL AND free_profile='native-static-free-v2'
      AND approved_runtime_sha256=new_runtime
      AND approved_snapshot='snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7'
      AND free_approval_expires_at>clock_timestamp()+interval '180 seconds'
      AND snapshot_expires_at>clock_timestamp()+interval '180 seconds';
 IF NOT FOUND THEN RAISE EXCEPTION 'Reviewed FEA runtime or existing approval unavailable'; END IF;
END $release$;
COMMIT;
