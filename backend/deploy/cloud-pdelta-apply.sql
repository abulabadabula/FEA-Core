BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='20s';
LOCK TABLE fea.analysis_runs IN SHARE ROW EXCLUSIVE MODE;
LOCK TABLE fea.analysis_jobs IN SHARE ROW EXCLUSIVE MODE;
DO $release$
DECLARE c fea.cloud_control%ROWTYPE; predicate text;
BEGIN
 SELECT * INTO STRICT c FROM fea.cloud_control WHERE singleton FOR UPDATE;
 IF c.accepting IS DISTINCT FROM true OR c.free_profile IS DISTINCT FROM 'native-static-free-v2'
 OR c.approved_snapshot IS DISTINCT FROM 'snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7'
 OR c.approved_pdelta_sha256 IS NOT NULL
 OR c.approved_runtime_sha256 IS DISTINCT FROM '9957d5ee2a14b5b813eeb0725d2ffc3ffe1b1c43736c24508047776406751022'
 OR c.free_approval_expires_at <= clock_timestamp()+interval '180 seconds'
 OR c.snapshot_expires_at <= clock_timestamp()+interval '180 seconds'
 OR (SELECT array_agg(version_num::text) FROM fea.alembic_version) IS DISTINCT FROM ARRAY['0028_analysis_runs']
 OR EXISTS(SELECT 1 FROM fea.analysis_jobs WHERE state NOT IN ('succeeded','failed','cancelled'))
 OR EXISTS(SELECT 1 FROM fea.cloud_observations WHERE singleton AND sandbox_hold_until>clock_timestamp())
 OR EXISTS(
   SELECT 1 FROM fea.analysis_runs r WHERE NOT r.paused
    AND jsonb_array_length(r.job_ids)<jsonb_array_length(r.request->'entries')
    AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j
      WHERE r.job_ids @> jsonb_build_array(j.id::text) AND j.state IN ('failed','cancelled'))
 )
 THEN RAISE EXCEPTION 'FEA release guard refused schema, runtime, or activity'; END IF;
 predicate := pg_get_functiondef('fea.free_static_plan_valid(jsonb)'::regprocedure);
 IF (length(predicate)-length(replace(predicate,'9957d5ee2a14b5b813eeb0725d2ffc3ffe1b1c43736c24508047776406751022','')))<>64
 OR position('469f5b75c747fa8f43b88eb9e1a0e0c0cfe7c74b79de7f2ab8957b4a449beec6' in predicate)>0 THEN
  RAISE EXCEPTION 'FEA modal predicate is not bound to the expected old runtime';
 END IF;
 UPDATE fea.cloud_control SET accepting=false,approved_runtime_sha256='469f5b75c747fa8f43b88eb9e1a0e0c0cfe7c74b79de7f2ab8957b4a449beec6' WHERE singleton;
 EXECUTE replace(predicate,'9957d5ee2a14b5b813eeb0725d2ffc3ffe1b1c43736c24508047776406751022','469f5b75c747fa8f43b88eb9e1a0e0c0cfe7c74b79de7f2ab8957b4a449beec6');
END $release$;
COMMIT;
