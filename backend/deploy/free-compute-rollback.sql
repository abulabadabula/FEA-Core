-- Pause cloud_control.accepting and restore modeling-only deployment first.
-- Keep reservations/usage and approval columns for cost accounting; never erase spending history.
DROP TRIGGER IF EXISTS fea_free_cloud_submission_v1 ON fea.analysis_jobs;
REVOKE ALL ON FUNCTION fea.free_cloud_delivery(uuid),fea.free_cloud_status() FROM fea_core_api;
REVOKE ALL ON FUNCTION fea.free_cloud_reserve_attempt(uuid,text),fea.free_cloud_consume(uuid,integer,text) FROM fea_core_worker;
-- Existing free-tier guard still rejects new jobs without the cloud UoW marker.
