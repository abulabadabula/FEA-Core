-- Removes ONLY this FEA Cron job and its dedicated Vault secret.
-- Does not drop extensions, schemas, FEA/business tables, data or Auth configuration.
DO $rollback$
DECLARE
    job_name constant text := 'fea_core_compensation_lokiupxjwajjrpafcweu_v1';
    secret_name constant text := 'fea_core_compensation_key_lokiupxjwajjrpafcweu_v1';
    marker constant text := 'FEA-Core dedicated compensation bearer key (managed v1)';
    existing record;
BEGIN
    PERFORM pg_advisory_xact_lock(761904138221);
    IF EXISTS(SELECT 1 FROM vault.secrets WHERE name=secret_name
              AND description IS DISTINCT FROM marker) THEN
        RAISE EXCEPTION 'Vault name conflicts; rollback made no changes';
    END IF;
    IF to_regclass('cron.job') IS NOT NULL THEN
        IF (SELECT count(*) FROM cron.job WHERE jobname=job_name)>1 THEN
            RAISE EXCEPTION 'Cron name conflicts; rollback made no changes';
        END IF;
        SELECT * INTO existing FROM cron.job WHERE jobname=job_name FOR UPDATE;
        IF FOUND THEN
            IF existing.database IS DISTINCT FROM current_database()
               OR existing.username IS DISTINCT FROM current_user
               OR position('https://fea-core-backend.vercel.app/api/v1/internal/cloud/compensate'
                           IN existing.command)=0
               OR position(secret_name IN existing.command)=0 THEN
                RAISE EXCEPTION 'Cron ownership/configuration conflicts; rollback made no changes';
            END IF;
            PERFORM cron.unschedule(existing.jobid);
        END IF;
    END IF;
    DELETE FROM vault.secrets WHERE name=secret_name AND description=marker;
END;
$rollback$;
