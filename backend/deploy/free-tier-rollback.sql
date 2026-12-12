-- Disable FEA writes and restore compatible API code before this operator-only rollback.
-- Removes only this add-on. No business table, Auth, extension, Cron or bucket is deleted.
DO $$ DECLARE target text; BEGIN
    FOREACH target IN ARRAY ARRAY['projects','models','model_branches','model_drafts',
                                  'model_revisions','analysis_plans','artifacts','analysis_jobs'] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS fea_free_tier_guard_v1 ON fea.%I',target);
    END LOOP;
    IF to_regclass('fea.project_tool_checks') IS NOT NULL THEN
        DROP TRIGGER IF EXISTS fea_free_tier_guard_v1 ON fea.project_tool_checks;
    END IF;
END $$;
DROP FUNCTION IF EXISTS fea.free_tier_write_guard();
DROP FUNCTION IF EXISTS fea.free_tier_api(uuid,text);
DROP FUNCTION IF EXISTS fea.free_tier_storage(text,bigint);
DROP FUNCTION IF EXISTS fea.free_tier_take(text,uuid,timestamptz,bigint,bigint);
DROP TABLE IF EXISTS fea.free_tier_usage;
