-- Hosted-only hardening. Leaves existing public/Auth/Storage functions unchanged.
DO $$
DECLARE item record;
BEGIN
  FOR item IN
    SELECT p.oid::regprocedure AS signature
    FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'fea'
      AND NOT EXISTS (
        SELECT 1 FROM unnest(p.proconfig) AS config WHERE config LIKE 'search_path=%'
      )
  LOOP
    EXECUTE format('ALTER FUNCTION %s SET search_path = pg_catalog, fea', item.signature);
  END LOOP;
END $$;
