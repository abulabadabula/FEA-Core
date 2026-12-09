
-- Operator-only Production Agent storage. Set fea.agent_runtime_role to the
-- existing restricted FEA API login in this SQL session before running.
BEGIN;

CREATE SCHEMA IF NOT EXISTS fea_agent;
REVOKE ALL ON SCHEMA fea_agent FROM PUBLIC;

CREATE TABLE IF NOT EXISTS fea_agent.sessions (
    cursor BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    tenant TEXT NOT NULL,
    project TEXT NOT NULL,
    owner TEXT NOT NULL,
    request TEXT NOT NULL,
    UNIQUE (tenant, project, owner, request)
);
CREATE INDEX IF NOT EXISTS sessions_scope
    ON fea_agent.sessions (tenant, project, owner, cursor);
CREATE TABLE IF NOT EXISTS fea_agent.requests (
    session TEXT NOT NULL REFERENCES fea_agent.sessions(id),
    id TEXT NOT NULL,
    digest TEXT NOT NULL,
    turn TEXT,
    PRIMARY KEY (session, id),
    UNIQUE (session, turn),
    CHECK (length(digest) = 64)
);
CREATE TABLE IF NOT EXISTS fea_agent.events (
    cursor BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session TEXT NOT NULL REFERENCES fea_agent.sessions(id),
    body TEXT NOT NULL CHECK (octet_length(body) <= 32768 AND jsonb_typeof(body::jsonb) = 'object')
);
CREATE INDEX IF NOT EXISTS events_session ON fea_agent.events (session, cursor);

ALTER TABLE fea_agent.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE fea_agent.sessions FORCE ROW LEVEL SECURITY;
ALTER TABLE fea_agent.requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE fea_agent.requests FORCE ROW LEVEL SECURITY;
ALTER TABLE fea_agent.events ENABLE ROW LEVEL SECURITY;
ALTER TABLE fea_agent.events FORCE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE fea_agent.sessions, fea_agent.requests, fea_agent.events FROM PUBLIC;
DROP POLICY IF EXISTS agent_session_owner ON fea_agent.sessions;
CREATE POLICY agent_session_owner ON fea_agent.sessions USING (
    tenant = current_setting('fea.tenant_id', true)
    AND project = current_setting('fea.project_id', true)
    AND owner = current_setting('fea.principal_id', true)
    AND fea.can_project(tenant::uuid, project::uuid, 'project:manage')
);
DROP POLICY IF EXISTS agent_request_owner ON fea_agent.requests;
CREATE POLICY agent_request_owner ON fea_agent.requests USING (
    EXISTS (SELECT 1 FROM fea_agent.sessions WHERE id = session)
);
DROP POLICY IF EXISTS agent_event_owner ON fea_agent.events;
CREATE POLICY agent_event_owner ON fea_agent.events USING (
    EXISTS (SELECT 1 FROM fea_agent.sessions WHERE id = session)
);

DO $$
DECLARE runtime_role TEXT := current_setting('fea.agent_runtime_role', true);
BEGIN
    IF runtime_role IS NULL OR NOT EXISTS (
        SELECT 1 FROM pg_roles r
        WHERE r.rolname = runtime_role AND r.rolcanlogin AND NOT r.rolsuper AND NOT r.rolbypassrls
          AND NOT r.rolcreatedb AND NOT r.rolcreaterole
          AND NOT EXISTS (
              SELECT 1 FROM pg_roles w
              WHERE w.rolname = 'fea_queue_worker' AND pg_has_role(r.oid, w.oid, 'MEMBER')
          )
          AND NOT EXISTS (
              SELECT 1 FROM pg_class c JOIN pg_namespace n ON c.relnamespace = n.oid
              WHERE n.nspname IN ('fea', 'fea_agent') AND c.relkind = 'r'
                AND pg_has_role(r.oid, c.relowner, 'USAGE')
          )
    ) OR NOT has_table_privilege(runtime_role, 'fea.projects', 'SELECT') THEN
        RAISE EXCEPTION 'Set fea.agent_runtime_role to the restricted FEA HTTP runtime role';
    END IF;
    EXECUTE format('GRANT USAGE ON SCHEMA fea_agent TO %I', runtime_role);
    EXECUTE format('GRANT SELECT, INSERT ON fea_agent.sessions, fea_agent.requests, fea_agent.events TO %I', runtime_role);
END $$;

COMMIT;
