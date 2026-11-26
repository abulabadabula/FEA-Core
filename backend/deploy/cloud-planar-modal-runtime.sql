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
UPDATE fea.cloud_control SET approved_runtime_sha256='fe8361c59239284de938a077c450f44dcad461a21c4ad917e0c512833f206490' WHERE singleton;
-- Admission remains paused; no approval/expiry, counters or resource budgets changed.
