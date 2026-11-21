-- Audited installation. No existing business/Auth tables or other jobs are changed.
-- Bootstrap the dedicated Vault slot using cloud-cron-prepare.sql and a bound
-- parameter from the ACL-restricted local file first; never insert a secret literal here.
CREATE EXTENSION IF NOT EXISTS pg_cron WITH SCHEMA pg_catalog;
CREATE EXTENSION IF NOT EXISTS pg_net WITH SCHEMA extensions;

DO $install$
DECLARE
    job_name constant text := 'fea_core_compensation_lokiupxjwajjrpafcweu_v1';
    expected_command constant text := $job$
    SELECT net.http_post(
        url := 'https://fea-core-backend.vercel.app/api/v1/internal/cloud/compensate',
        headers := jsonb_build_object(
            'Content-Type','application/json',
            'Authorization','Bearer ' || (
                SELECT decrypted_secret FROM vault.decrypted_secrets
                WHERE name='fea_core_compensation_key_lokiupxjwajjrpafcweu_v1'
            )
        ),
        body := '{}'::jsonb,
        timeout_milliseconds := 30000
    );
    $job$;
    existing record;
BEGIN
    PERFORM pg_advisory_xact_lock(761904138221);
    IF NOT EXISTS(SELECT 1 FROM vault.secrets
       WHERE name='fea_core_compensation_key_lokiupxjwajjrpafcweu_v1'
         AND description='FEA-Core dedicated compensation bearer key (managed v1)') THEN
        RAISE EXCEPTION 'Dedicated FEA Vault credential must be provisioned first';
    END IF;
    IF (SELECT count(*) FROM cron.job WHERE jobname=job_name)>1 THEN
        RAISE EXCEPTION 'FEA Cron name is ambiguous; no jobs were changed';
    END IF;
    SELECT * INTO existing FROM cron.job WHERE jobname=job_name FOR UPDATE;
    IF FOUND THEN
        IF existing.schedule IS DISTINCT FROM '*/2 * * * *'
           OR existing.command IS DISTINCT FROM expected_command
           OR existing.database IS DISTINCT FROM current_database()
           OR existing.username IS DISTINCT FROM current_user
           OR existing.active IS DISTINCT FROM true THEN
            RAISE EXCEPTION 'FEA Cron name conflicts; no jobs were changed';
        END IF;
        -- Exact existing FEA job: repeat installation performs no update.
    ELSE
        PERFORM cron.schedule(job_name,'*/2 * * * *',expected_command);
    END IF;
END;
$install$;

-- End the bootstrap delegation. Runtime roles retain no Vault-management function.
DROP FUNCTION IF EXISTS fea._provision_compensation_secret_v1(text);
