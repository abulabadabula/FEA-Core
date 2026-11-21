-- AUDITED FEA-only bootstrap. Never contains a credential value.
-- The one-shot helper is sealed/dropped after successful Vault provisioning.
CREATE EXTENSION IF NOT EXISTS pg_cron WITH SCHEMA pg_catalog;
CREATE EXTENSION IF NOT EXISTS pg_net WITH SCHEMA extensions;

-- Deliberately CREATE (not REPLACE): a collision stops instead of replacing a function.
CREATE FUNCTION fea._provision_compensation_secret_v1(token text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,vault AS $$
DECLARE
    secret_name constant text := 'fea_core_compensation_key_lokiupxjwajjrpafcweu_v1';
    marker constant text := 'FEA-Core dedicated compensation bearer key (managed v1)';
    existing_id uuid;
    existing_value text;
    existing_description text;
BEGIN
    IF token IS NULL OR token !~ '^[A-Za-z0-9_-]{43}$' THEN
        RAISE EXCEPTION 'Invalid FEA bootstrap credential';
    END IF;
    SELECT id,decrypted_secret,description
      INTO existing_id,existing_value,existing_description
      FROM vault.decrypted_secrets WHERE name=secret_name;
    IF FOUND THEN
        IF existing_description IS DISTINCT FROM marker OR existing_value IS DISTINCT FROM token THEN
            RAISE EXCEPTION 'Dedicated FEA Vault slot conflicts; no secret was changed';
        END IF;
        RETURN existing_id;
    END IF;
    RETURN vault.create_secret(token,secret_name,marker);
END;
$$;
REVOKE ALL ON FUNCTION fea._provision_compensation_secret_v1(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fea._provision_compensation_secret_v1(text) TO fea_core_worker;
COMMENT ON FUNCTION fea._provision_compensation_secret_v1(text)
    IS 'FEA-Core one-shot provisioner v1; fixed dedicated Vault slot only';
