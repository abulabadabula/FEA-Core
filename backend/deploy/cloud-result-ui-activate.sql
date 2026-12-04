-- Manual release after pausing admission and confirming the previous deployment has drained.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='20s';
LOCK TABLE fea.analysis_runs IN SHARE ROW EXCLUSIVE MODE;
LOCK TABLE fea.analysis_jobs IN SHARE ROW EXCLUSIVE MODE;
DO $release$
DECLARE
 c fea.cloud_control%ROWTYPE;
 predicate text;
 old_runtime constant text := '40caacfad1b74ab70cd466de0400ae59c1297f6b1695df227d38cd0cb26396bb';
 new_runtime constant text := '931438ce283abb31263b33101a110ae1efb0fdb82db4675f88943899ebcb1c4e';
BEGIN
 SELECT * INTO STRICT c FROM fea.cloud_control WHERE singleton FOR UPDATE;
 IF c.accepting IS DISTINCT FROM false
 OR c.free_profile IS DISTINCT FROM 'native-static-free-v2'
 OR c.approved_snapshot IS DISTINCT FROM 'snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7'
 OR c.approved_runtime_sha256 IS DISTINCT FROM old_runtime
 OR c.approved_pdelta_sha256 IS DISTINCT FROM old_runtime
 OR (c.free_approval_expires_at > clock_timestamp()+interval '180 seconds') IS DISTINCT FROM true
 OR (c.snapshot_expires_at > clock_timestamp()+interval '180 seconds') IS DISTINCT FROM true
 OR (SELECT array_agg(version_num::text) FROM fea.alembic_version) IS DISTINCT FROM ARRAY['0028_analysis_runs']
 OR EXISTS(SELECT 1 FROM fea.analysis_jobs WHERE state NOT IN ('succeeded','failed','cancelled'))
 OR EXISTS(SELECT 1 FROM fea.cloud_observations WHERE singleton AND sandbox_hold_until>clock_timestamp())
 OR EXISTS(
   SELECT 1 FROM fea.analysis_runs r WHERE NOT r.paused
    AND jsonb_array_length(r.job_ids)<jsonb_array_length(r.request->'entries')
    AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j
      WHERE r.job_ids @> jsonb_build_array(j.id::text) AND j.state IN ('failed','cancelled'))
 )
 THEN RAISE EXCEPTION 'FEA activation requires paused admission, the previous approval and an idle queue'; END IF;
 predicate := pg_get_functiondef('fea.free_static_plan_valid(jsonb)'::regprocedure);
 IF length(predicate)-length(replace(predicate,old_runtime,''))<>length(old_runtime)
 OR position(new_runtime in predicate)>0 THEN
  RAISE EXCEPTION 'FEA modal predicate is not bound to the previous reviewed runtime';
 END IF;
 EXECUTE replace(predicate,old_runtime,new_runtime);
 UPDATE fea.cloud_control SET approved_pdelta_sha256=NULL,approved_runtime_sha256=new_runtime WHERE singleton;
END $release$;
COMMIT;
