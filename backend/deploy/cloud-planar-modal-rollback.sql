-- Operator-only: run in one transaction, after reviewing the free policy/preflight.
-- Read-only guard locks; no jobs, counters, Auth, extensions, Cron or user data changed.
DO $guard$
DECLARE c fea.cloud_control%ROWTYPE;
BEGIN
 PERFORM set_config('lock_timeout','5000ms',true);
 LOCK TABLE fea.analysis_jobs IN SHARE ROW EXCLUSIVE MODE;
 SELECT * INTO STRICT c FROM fea.cloud_control WHERE singleton FOR UPDATE;
 IF c.accepting OR c.free_profile IS DISTINCT FROM 'native-static-free-v2'
  OR c.approved_snapshot IS DISTINCT FROM 'snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7'
  OR c.approved_runtime_sha256 IS NULL
  OR c.approved_runtime_sha256 NOT IN ('2c1595cacebe19abdfa1826de68556570b935a8e164a8a68e95c923ec4e48a6e','fe8361c59239284de938a077c450f44dcad461a21c4ad917e0c512833f206490') THEN
   RAISE EXCEPTION 'FEA modal release requires paused, expected existing profile/runtime';
 END IF;
 IF EXISTS(SELECT 1 FROM fea.analysis_jobs WHERE state NOT IN ('succeeded','failed','cancelled')) THEN
   RAISE EXCEPTION 'Existing FEA tasks must finish; no task was changed';
 END IF;
END $guard$;
CREATE OR REPLACE FUNCTION fea.free_static_plan_valid(payload jsonb) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
 SELECT coalesce((SELECT (
    payload->'request'->>'kind'='linear_static'
    AND (payload->'execution'->'budgets'->>'wall_time_seconds')::numeric<=30
    AND (payload->'execution'->'budgets'->>'memory_mib')::numeric<=512
    AND CASE WHEN c.free_profile='native2d-free-v1' THEN
        payload->'solver'->>'engine'='native-2d'
        AND (payload->'execution'->'budgets'->>'max_dofs')::integer<=300
      WHEN c.free_profile='native-static-free-v2' THEN
        payload->'solver'->>'engine' IN ('native-2d','native-3d','native-shell-3d','native-connected-3d')
        AND jsonb_array_length(payload->'request'->'case_ids')=1
        AND (payload->'execution'->'settings'->'postprocessing'->>'max_field_rows')::integer<=20000
        AND (payload->'execution'->'budgets'->>'max_dofs')::integer
            <=CASE WHEN payload->'solver'->>'engine'='native-2d' THEN 300 ELSE 6000 END
        AND jsonb_array_length(coalesce(payload->'execution'->'settings'->'postprocessing'->'combinations','[]'::jsonb))=0
        AND jsonb_array_length(coalesce(payload->'execution'->'settings'->'postprocessing'->'envelopes','[]'::jsonb))=0
        AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(payload->'execution'->'settings'->'solver_options') o
            WHERE payload->'solver'->>'engine'<>'native-2d' AND o->>'name'='member_stations'
              AND (o->>'value')::integer NOT BETWEEN 2 AND 3)
      ELSE false END
 ) OR (
    payload->'request'->>'kind'='modal'
    AND c.free_profile='native-static-free-v2'
    AND c.approved_runtime_sha256='2c1595cacebe19abdfa1826de68556570b935a8e164a8a68e95c923ec4e48a6e'
    AND payload->'solver'->>'engine'='native-modal-3d'
    AND payload->'execution'->>'result_stage'='modal'
    AND (payload->'execution'->'budgets'->>'wall_time_seconds')::numeric BETWEEN 0.001 AND 30
    AND (payload->'execution'->'budgets'->>'memory_mib')::numeric BETWEEN 1 AND 512
    AND (payload->'execution'->'budgets'->>'max_dofs')::integer BETWEEN 1 AND 6000
    AND jsonb_array_length(payload->'request'->'case_ids')=1
    AND payload->'request'->'case_ids'->>0=payload->'execution'->'modal'->'analysis'->>'case_id'
    AND jsonb_array_length(payload->'request'->'output_fields')=2
    AND payload->'request'->'output_fields' @> '["modal_summary","modal_shape"]'::jsonb
    AND payload->'execution'->'settings'->'modal'=payload->'execution'->'modal'->'analysis'
    AND jsonb_typeof(payload->'execution'->'modal'->'analysis'->'mass')='object'
    AND (payload->'execution'->'modal'->'analysis'->'mass'->'element_self_mass'='true'::jsonb
      OR jsonb_array_length(coalesce(payload->'execution'->'modal'->'analysis'->'mass'->'nodal','[]'::jsonb))>0
      OR jsonb_array_length(coalesce(payload->'execution'->'modal'->'analysis'->'mass'->'load_patterns','[]'::jsonb))>0)
    AND (payload->'execution'->'modal'->'analysis'->'settings'->>'modes')::integer BETWEEN 1 AND 6
    AND (payload->'execution'->'modal'->'analysis'->'settings'->>'max_reduced_dofs')::integer BETWEEN 1 AND 600
    AND (payload->'execution'->'modal'->>'reduced_dofs')::integer BETWEEN 1 AND 600
    AND (payload->'execution'->'modal'->>'physical_dofs')::integer BETWEEN 1 AND 6000
    AND coalesce(payload->'execution'->'modal'->'analysis'->'settings'->>'method','reciprocal_symmetric_dense/1')='reciprocal_symmetric_dense/1'
    AND coalesce(payload->'execution'->'modal'->'analysis'->'settings'->>'verification','dense_spectral/1')='dense_spectral/1'
    AND coalesce(payload->'execution'->'settings'->'postprocessing','null'::jsonb)='null'::jsonb
    AND jsonb_array_length(payload->'execution'->'settings'->'solver_options')=0
 ) FROM fea.cloud_control c WHERE singleton),false)
$$;
REVOKE ALL ON FUNCTION fea.free_static_plan_valid(jsonb) FROM PUBLIC;

UPDATE fea.cloud_control SET approved_runtime_sha256='2c1595cacebe19abdfa1826de68556570b935a8e164a8a68e95c923ec4e48a6e' WHERE singleton;
-- Admission stays paused; restore both previous deployments before any explicit resume.
