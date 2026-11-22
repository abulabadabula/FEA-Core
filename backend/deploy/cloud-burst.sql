-- User requested burst capacity; no counter resets or resource-budget increases.
ALTER TABLE fea.cloud_control DROP CONSTRAINT IF EXISTS cloud_control_daily_limit_check;
ALTER TABLE fea.cloud_control ADD CONSTRAINT cloud_control_daily_limit_check CHECK(daily_limit BETWEEN 1 AND 30);
ALTER TABLE fea.cloud_control DROP CONSTRAINT IF EXISTS cloud_control_account_daily_limit_check;
ALTER TABLE fea.cloud_control ADD CONSTRAINT cloud_control_account_daily_limit_check CHECK(account_daily_limit BETWEEN 1 AND 20);
ALTER TABLE fea.cloud_control DROP CONSTRAINT IF EXISTS cloud_control_monthly_limit_check;
ALTER TABLE fea.cloud_control ADD CONSTRAINT cloud_control_monthly_limit_check CHECK(monthly_limit BETWEEN 1 AND 80);
UPDATE fea.cloud_control SET daily_limit=30,account_daily_limit=20,monthly_limit=80 WHERE singleton;

CREATE OR REPLACE FUNCTION fea.free_cloud_status() RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea,pg_temp AS $$
    SELECT jsonb_build_object('profile','native2d-free-v1','profile_valid',fea.free_cloud_profile_valid(),
      'accepting',c.accepting,'resource_available',
        coalesce(u.creations,0)<90 AND coalesce(u.cpu_seconds,0)+75<=7200
        AND coalesce(u.memory_gb_seconds,0)+240<=108000 AND coalesce(u.consumers,0)<600,
      'limits',jsonb_build_object('account_day',c.account_daily_limit,'global_day',c.daily_limit,'global_month',c.monthly_limit,'attempts',3,'dofs',300,'wall_seconds',30,'output_bytes',1048576),
      'remaining',jsonb_build_object('global_day',greatest(0,c.daily_limit-coalesce((SELECT count FROM fea.cloud_admissions
          WHERE period=(clock_timestamp() AT TIME ZONE 'UTC')::date AND scope='day' AND principal_id='00000000-0000-0000-0000-000000000000'),0)),
        'global_month',greatest(0,c.monthly_limit-coalesce((SELECT count FROM fea.cloud_admissions WHERE period=date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date
          AND scope='month' AND principal_id='00000000-0000-0000-0000-000000000000'),0)),
        'account_day',CASE WHEN nullif(current_setting('fea.principal_id',true),'') IS NULL THEN NULL ELSE greatest(0,c.account_daily_limit-coalesce((SELECT count FROM fea.cloud_admissions
          WHERE period=(clock_timestamp() AT TIME ZONE 'UTC')::date AND scope='account' AND principal_id=nullif(current_setting('fea.principal_id',true),'')::uuid),0)) END,
        'vm_creations',greatest(0,90-coalesce(u.creations,0))))
    FROM fea.cloud_control c LEFT JOIN fea.free_cloud_usage u ON u.period=date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date
    WHERE c.singleton
$$;
REVOKE ALL ON FUNCTION fea.free_cloud_status() FROM PUBLIC;


GRANT EXECUTE ON FUNCTION fea.free_cloud_status() TO fea_core_api;
