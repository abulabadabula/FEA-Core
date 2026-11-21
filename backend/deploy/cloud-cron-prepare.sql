-- Disabled by the owner's free-tier / local-only policy.
-- Do not create hosted timers or cloud execution secrets.
DO $$ BEGIN RAISE EXCEPTION 'FEA cloud scheduling is disabled by cost policy'; END $$;
