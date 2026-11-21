CREATE SCHEMA IF NOT EXISTS fea;

BEGIN;

CREATE TABLE fea.alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001_identity_projects

CREATE TABLE fea.users (
    id UUID NOT NULL, 
    external_subject VARCHAR(255) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_users PRIMARY KEY (id), 
    CONSTRAINT uq_users_external_subject UNIQUE (external_subject)
);

CREATE TABLE fea.tenants (
    id UUID NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    CONSTRAINT pk_tenants PRIMARY KEY (id), 
    CONSTRAINT ck_tenants_name CHECK (btrim(name) <> '')
);

CREATE TABLE fea.memberships (
    tenant_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    role VARCHAR(20) NOT NULL, 
    active BOOLEAN DEFAULT 'true' NOT NULL, 
    CONSTRAINT pk_memberships PRIMARY KEY (tenant_id, user_id), 
    CONSTRAINT ck_memberships_role CHECK (role IN ('owner','admin','editor','analyst','viewer')), 
        CONSTRAINT fk_memberships_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES
fea.tenants (id),
    CONSTRAINT fk_memberships_user_id_users FOREIGN KEY(user_id) REFERENCES fea.users (id)
);

CREATE TABLE fea.projects (
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    created_by UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_projects PRIMARY KEY (id), 
    CONSTRAINT uq_projects_tenant_id_id UNIQUE (tenant_id, id), 
        CONSTRAINT fk_projects_tenant_id_created_by_memberships FOREIGN KEY(tenant_id,
created_by) REFERENCES fea.memberships (tenant_id, user_id),
    CONSTRAINT ck_projects_name CHECK (btrim(name) <> ''), 
    CONSTRAINT fk_projects_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES fea.tenants (id)
);

CREATE INDEX ix_projects_tenant_created ON fea.projects (tenant_id, created_at);

CREATE TABLE fea.project_memberships (
    tenant_id UUID NOT NULL, 
    project_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    role VARCHAR(20) NOT NULL, 
    CONSTRAINT pk_project_memberships PRIMARY KEY (tenant_id, project_id, user_id), 
        CONSTRAINT fk_project_memberships_tenant_id_project_id_projects FOREIGN KEY(tenant_id,
project_id) REFERENCES fea.projects (tenant_id, id),
        CONSTRAINT fk_project_memberships_tenant_id_user_id_memberships FOREIGN KEY(tenant_id,
user_id) REFERENCES fea.memberships (tenant_id, user_id),
        CONSTRAINT ck_project_memberships_role CHECK (role IN
('owner','admin','editor','analyst','viewer'))
);

CREATE FUNCTION fea.context_tenant() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT
nullif(current_setting('fea.tenant_id', true), '')::uuid $$;

CREATE FUNCTION fea.context_principal() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT
nullif(current_setting('fea.principal_id', true), '')::uuid $$;

CREATE FUNCTION fea.context_project() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT
nullif(current_setting('fea.project_id', true), '')::uuid $$;

CREATE FUNCTION fea.has_membership(t uuid) RETURNS boolean LANGUAGE sql STABLE AS $$ SELECT t =
fea.context_tenant() AND EXISTS (SELECT 1 FROM fea.memberships WHERE tenant_id = t AND user_id =
fea.context_principal() AND active) $$;

ALTER TABLE fea.users ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.users FORCE ROW LEVEL SECURITY;

CREATE POLICY scope_access ON fea.users USING (id = fea.context_principal() AND
fea.context_tenant() IS NOT NULL) WITH CHECK (id = fea.context_principal() AND
fea.context_tenant() IS NOT NULL);

ALTER TABLE fea.tenants ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.tenants FORCE ROW LEVEL SECURITY;

CREATE POLICY scope_access ON fea.tenants USING (fea.has_membership(id)) WITH CHECK
(fea.has_membership(id));

ALTER TABLE fea.memberships ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.memberships FORCE ROW LEVEL SECURITY;

CREATE POLICY scope_access ON fea.memberships USING (tenant_id = fea.context_tenant() AND
user_id = fea.context_principal()) WITH CHECK (tenant_id = fea.context_tenant() AND user_id =
fea.context_principal());

ALTER TABLE fea.projects ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.projects FORCE ROW LEVEL SECURITY;

CREATE POLICY scope_access ON fea.projects USING (fea.has_membership(tenant_id) AND id =
fea.context_project()) WITH CHECK (fea.has_membership(tenant_id) AND id = fea.context_project());

ALTER TABLE fea.project_memberships ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.project_memberships FORCE ROW LEVEL SECURITY;

CREATE POLICY scope_access ON fea.project_memberships USING (fea.has_membership(tenant_id) AND
project_id = fea.context_project()) WITH CHECK (fea.has_membership(tenant_id) AND project_id =
fea.context_project());

INSERT INTO fea.alembic_version (version_num) VALUES ('0001_identity_projects') RETURNING fea.alembic_version.version_num;

-- Running upgrade 0001_identity_projects -> 0002_model_storage

CREATE TABLE fea.models (
    id UUID NOT NULL, 
    dimension INTEGER NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    tenant_id UUID NOT NULL, 
    project_id UUID NOT NULL, 
    CONSTRAINT pk_models PRIMARY KEY (id), 
    CONSTRAINT uq_models_tenant_id_project_id_id UNIQUE (tenant_id, project_id, id), 
        CONSTRAINT uq_models_tenant_id_project_id_id_dimension UNIQUE (tenant_id, project_id,
id, dimension),
        CONSTRAINT fk_models_tenant_id_project_id_projects FOREIGN KEY(tenant_id, project_id)
REFERENCES fea.projects (tenant_id, id),
    CONSTRAINT ck_models_dimension CHECK (dimension IN (2,3)), 
    CONSTRAINT ck_models_name CHECK (btrim(name) <> '')
);

CREATE INDEX ix_models_project ON fea.models (tenant_id, project_id);

CREATE TABLE fea.model_branches (
    id UUID NOT NULL, 
    model_id UUID NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    head_revision_id UUID, 
    version INTEGER DEFAULT '0' NOT NULL, 
    tenant_id UUID NOT NULL, 
    project_id UUID NOT NULL, 
    CONSTRAINT pk_model_branches PRIMARY KEY (id), 
        CONSTRAINT uq_model_branches_tenant_id_project_id_model_id_id UNIQUE (tenant_id,
project_id, model_id, id),
        CONSTRAINT uq_model_branches_tenant_id_project_id_model_id_name UNIQUE (tenant_id,
project_id, model_id, name),
        CONSTRAINT fk_model_branches_tenant_id_project_id_model_id_models FOREIGN KEY(tenant_id,
project_id, model_id) REFERENCES fea.models (tenant_id, project_id, id),
    CONSTRAINT ck_model_branches_version CHECK (version >= 0), 
    CONSTRAINT ck_model_branches_name CHECK (btrim(name) <> '')
);

CREATE TABLE fea.model_drafts (
    id UUID NOT NULL, 
    model_id UUID NOT NULL, 
    branch_id UUID NOT NULL, 
    source_json JSONB NOT NULL, 
    version INTEGER DEFAULT '0' NOT NULL, 
    tenant_id UUID NOT NULL, 
    project_id UUID NOT NULL, 
    CONSTRAINT pk_model_drafts PRIMARY KEY (id), 
        CONSTRAINT uq_model_drafts_tenant_id_project_id_branch_id UNIQUE (tenant_id, project_id,
branch_id),
        CONSTRAINT fk_model_drafts_tenant_id_project_id_model_id_branch_id_fe4f FOREIGN
KEY(tenant_id, project_id, model_id, branch_id) REFERENCES fea.model_branches (tenant_id,
project_id, model_id, id),
    CONSTRAINT ck_model_drafts_version CHECK (version >= 0), 
    CONSTRAINT ck_model_drafts_source_object CHECK (jsonb_typeof(source_json) = 'object')
);

CREATE TABLE fea.model_revisions (
    id UUID NOT NULL, 
    model_id UUID NOT NULL, 
    branch_id UUID NOT NULL, 
    base_revision_id UUID, 
    dimension INTEGER NOT NULL, 
    created_by UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    source_profile VARCHAR(100) NOT NULL, 
    schema_version VARCHAR(50) NOT NULL, 
    canonicalizer_version VARCHAR(50) NOT NULL, 
    source_hash VARCHAR(71) NOT NULL, 
    content_hash VARCHAR(71) NOT NULL, 
    source_json JSONB NOT NULL, 
    canonical_json JSONB NOT NULL, 
    library_snapshot JSONB NOT NULL, 
    source_bytes BYTEA NOT NULL, 
    canonical_bytes BYTEA NOT NULL, 
    tenant_id UUID NOT NULL, 
    project_id UUID NOT NULL, 
    CONSTRAINT pk_model_revisions PRIMARY KEY (id), 
        CONSTRAINT uq_model_revisions_tenant_id_project_id_model_id_id UNIQUE (tenant_id,
project_id, model_id, id),
        CONSTRAINT fk_model_revisions_tenant_id_project_id_model_id_dimens_186d FOREIGN
KEY(tenant_id, project_id, model_id, dimension) REFERENCES fea.models (tenant_id, project_id,
id, dimension),
        CONSTRAINT fk_model_revisions_tenant_id_project_id_model_id_branch_c165 FOREIGN
KEY(tenant_id, project_id, model_id, branch_id) REFERENCES fea.model_branches (tenant_id,
project_id, model_id, id),
        CONSTRAINT fk_model_revisions_tenant_id_project_id_model_id_base_r_70cd FOREIGN
KEY(tenant_id, project_id, model_id, base_revision_id) REFERENCES fea.model_revisions
(tenant_id, project_id, model_id, id),
        CONSTRAINT fk_model_revisions_tenant_id_created_by_memberships FOREIGN KEY(tenant_id,
created_by) REFERENCES fea.memberships (tenant_id, user_id),
    CONSTRAINT ck_model_revisions_schema_version CHECK (schema_version = 'fea-model/1.0'), 
        CONSTRAINT ck_model_revisions_canonicalizer CHECK (canonicalizer_version =
'fea-canonical-json/1'),
    CONSTRAINT ck_model_revisions_source_object CHECK (jsonb_typeof(source_json) = 'object'), 
        CONSTRAINT ck_model_revisions_canonical_object CHECK (jsonb_typeof(canonical_json) =
'object'),
        CONSTRAINT ck_model_revisions_library_object CHECK (jsonb_typeof(library_snapshot) =
'object'),
        CONSTRAINT ck_model_revisions_source_profile CHECK (btrim(source_profile) <> ''),
        CONSTRAINT ck_model_revisions_library_snapshot CHECK
        (library_snapshot = COALESCE(source_json -> 'library', '{}'::jsonb)),
        CONSTRAINT ck_model_revisions_source_hash CHECK (source_hash = 'sha256:' ||
encode(sha256(source_bytes), 'hex')),
        CONSTRAINT ck_model_revisions_content_hash CHECK (content_hash = 'sha256:' ||
encode(sha256(canonical_bytes), 'hex')),
        CONSTRAINT ck_model_revisions_source_bytes CHECK (convert_from(source_bytes,
'UTF8')::jsonb = source_json),
        CONSTRAINT ck_model_revisions_canonical_bytes CHECK ((convert_from(canonical_bytes,
'UTF8')::jsonb -> 'model') IS NOT DISTINCT FROM canonical_json),
        CONSTRAINT ck_model_revisions_bytes_canonicalizer CHECK
        ((convert_from(canonical_bytes, 'UTF8')::jsonb ->> 'canonicalizer')
        IS NOT DISTINCT FROM canonicalizer_version),
        CONSTRAINT ck_model_revisions_canonical_schema CHECK ((canonical_json ->>
'schema_version') IS NOT DISTINCT FROM schema_version),
        CONSTRAINT ck_model_revisions_canonical_dimension CHECK ((canonical_json ->>
'dimension') IS NOT DISTINCT FROM dimension::text)
);

CREATE INDEX ix_revisions_project_created ON fea.model_revisions (tenant_id, project_id,
created_at);

ALTER TABLE fea.model_branches ADD CONSTRAINT fk_branches_head_revision FOREIGN KEY(tenant_id,
project_id, model_id, head_revision_id) REFERENCES fea.model_revisions (tenant_id, project_id,
model_id, id);

CREATE FUNCTION fea.reject_revision_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
RAISE EXCEPTION 'IMMUTABLE_REVISION' USING ERRCODE = '55000'; END $$;

CREATE TRIGGER revision_immutable BEFORE UPDATE OR DELETE ON fea.model_revisions FOR EACH ROW
EXECUTE FUNCTION fea.reject_revision_mutation();

ALTER TABLE fea.models ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.models FORCE ROW LEVEL SECURITY;

CREATE POLICY scope_access ON fea.models USING (fea.has_membership(tenant_id) AND project_id =
fea.context_project()) WITH CHECK (fea.has_membership(tenant_id) AND project_id =
fea.context_project());

ALTER TABLE fea.model_branches ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.model_branches FORCE ROW LEVEL SECURITY;

CREATE POLICY scope_access ON fea.model_branches USING (fea.has_membership(tenant_id) AND
project_id = fea.context_project()) WITH CHECK (fea.has_membership(tenant_id) AND project_id =
fea.context_project());

ALTER TABLE fea.model_drafts ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.model_drafts FORCE ROW LEVEL SECURITY;

CREATE POLICY scope_access ON fea.model_drafts USING (fea.has_membership(tenant_id) AND
project_id = fea.context_project()) WITH CHECK (fea.has_membership(tenant_id) AND project_id =
fea.context_project());

ALTER TABLE fea.model_revisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.model_revisions FORCE ROW LEVEL SECURITY;

CREATE POLICY scope_access ON fea.model_revisions USING (fea.has_membership(tenant_id) AND
project_id = fea.context_project()) WITH CHECK (fea.has_membership(tenant_id) AND project_id =
fea.context_project());

UPDATE fea.alembic_version SET version_num='0002_model_storage' WHERE fea.alembic_version.version_num = '0001_identity_projects';

-- Running upgrade 0002_model_storage -> 0003_identity_authorization

ALTER TABLE fea.project_memberships ADD COLUMN active boolean NOT NULL DEFAULT true;

CREATE TABLE fea.identity_bindings (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    issuer VARCHAR(512) NOT NULL, 
    subject VARCHAR(255) NOT NULL, 
    active BOOLEAN DEFAULT 'true' NOT NULL, 
    CONSTRAINT pk_identity_bindings PRIMARY KEY (id), 
    CONSTRAINT uq_identity_bindings_issuer_subject UNIQUE (issuer, subject), 
    CONSTRAINT fk_identity_bindings_user_id_users FOREIGN KEY(user_id) REFERENCES fea.users (id)
);

ALTER TABLE fea.identity_bindings ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON fea.identity_bindings FROM PUBLIC;

CREATE TABLE fea.auth_credentials (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    project_id UUID, 
    kind VARCHAR(20) NOT NULL, 
    token_hash VARCHAR(64) NOT NULL, 
    scopes JSONB NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    CONSTRAINT pk_auth_credentials PRIMARY KEY (id), 
        CONSTRAINT fk_auth_credentials_tenant_id_user_id_memberships FOREIGN KEY(tenant_id,
user_id) REFERENCES fea.memberships (tenant_id, user_id),
        CONSTRAINT fk_auth_credentials_tenant_id_project_id_projects FOREIGN KEY(tenant_id,
project_id) REFERENCES fea.projects (tenant_id, id),
    CONSTRAINT ck_auth_credentials_kind CHECK (kind IN ('local','service')), 
        CONSTRAINT ck_auth_credentials_service_project CHECK (kind <> 'service' OR project_id IS
NOT NULL),
    CONSTRAINT ck_auth_credentials_token_hash CHECK (token_hash ~ '^[0-9a-f]{64}$'), 
        CONSTRAINT ck_auth_credentials_scopes CHECK (jsonb_typeof(scopes) = 'array' AND
jsonb_array_length(scopes)>0),
    CONSTRAINT fk_auth_credentials_user_id_users FOREIGN KEY(user_id) REFERENCES fea.users (id), 
    CONSTRAINT uq_auth_credentials_token_hash UNIQUE (token_hash)
);

ALTER TABLE fea.auth_credentials ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON fea.auth_credentials FROM PUBLIC;

CREATE FUNCTION fea.authenticate_token(wanted_hash text)
RETURNS TABLE(credential_id uuid,user_id uuid,tenant_id uuid,project_id uuid,
kind text,scopes jsonb,expires_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea AS $$
SELECT c.id,c.user_id,c.tenant_id,c.project_id,c.kind::text,c.scopes,c.expires_at
FROM fea.auth_credentials c WHERE c.token_hash=wanted_hash
AND c.revoked_at IS NULL AND c.expires_at>statement_timestamp() $$;

REVOKE ALL ON FUNCTION fea.authenticate_token(text) FROM PUBLIC;

CREATE FUNCTION fea.resolve_identity(wanted_issuer text,wanted_subject text)
RETURNS TABLE(user_id uuid,binding_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea AS $$
SELECT b.user_id,b.id FROM fea.identity_bindings b
WHERE b.issuer=wanted_issuer AND b.subject=wanted_subject AND b.active $$;

REVOKE ALL ON FUNCTION fea.resolve_identity(text,text) FROM PUBLIC;

CREATE FUNCTION fea.credential_allows(t uuid,p uuid,a text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea AS $$
SELECT nullif(current_setting('fea.credential_id',true),'') IS NULL OR EXISTS(
SELECT 1 FROM fea.auth_credentials c
WHERE c.id=nullif(current_setting('fea.credential_id',true),'')::uuid
AND c.user_id=fea.context_principal() AND c.tenant_id=t
AND (c.project_id IS NULL OR c.project_id=p) AND c.scopes ? a
AND c.revoked_at IS NULL AND c.expires_at>statement_timestamp()) $$;

CREATE FUNCTION fea.identity_alive() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea AS $$
SELECT (nullif(current_setting('fea.identity_expires_at',true),'') IS NULL
OR
nullif(current_setting('fea.identity_expires_at',true),'')::timestamptz>statement_timestamp())
AND (nullif(current_setting('fea.binding_id',true),'') IS NULL OR EXISTS(
SELECT 1 FROM fea.identity_bindings b
WHERE b.id=nullif(current_setting('fea.binding_id',true),'')::uuid
AND b.user_id=fea.context_principal() AND b.active)) $$;

CREATE FUNCTION fea.role_allows(r text,a text) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
SELECT a=ANY(CASE r WHEN 'viewer' THEN ARRAY['model:read','results:read']::text[] WHEN 'analyst'
THEN
ARRAY['analysis:cancel','analysis:submit','model:read','results:export','results:read']::text[]
WHEN 'editor' THEN
ARRAY['analysis:cancel','analysis:submit','model:read','model:write','optimization:run','proposal:apply','results:export','results:read']::text[]
WHEN 'admin' THEN
ARRAY['analysis:cancel','analysis:cancel:any','analysis:submit','model:read','model:write','optimization:run','project:manage','proposal:apply','results:export','results:read']::text[]
WHEN 'owner' THEN
ARRAY['analysis:cancel','analysis:cancel:any','analysis:submit','model:read','model:write','optimization:run','project:manage','proposal:apply','results:export','results:read']::text[]
ELSE '{}'::text[] END) $$;

DROP POLICY scope_access ON fea.memberships;

CREATE POLICY scope_access ON fea.memberships
USING(user_id=fea.context_principal()
AND (fea.context_tenant() IS NULL OR tenant_id=fea.context_tenant()))
WITH CHECK(user_id=fea.context_principal() AND tenant_id=fea.context_tenant());

DROP POLICY scope_access ON fea.project_memberships;

CREATE POLICY scope_access ON fea.project_memberships
USING(user_id=fea.context_principal() AND project_id=fea.context_project()
AND (fea.context_tenant() IS NULL OR tenant_id=fea.context_tenant()))
WITH CHECK(user_id=fea.context_principal() AND project_id=fea.context_project()
AND tenant_id=fea.context_tenant());

CREATE FUNCTION fea.can_project(t uuid,p uuid,a text) RETURNS boolean LANGUAGE sql STABLE AS $$
SELECT p=fea.context_project() AND (fea.context_tenant() IS NULL OR t=fea.context_tenant())
AND fea.identity_alive() AND fea.credential_allows(t,p,a) AND EXISTS(
SELECT 1 FROM fea.memberships m LEFT JOIN fea.project_memberships pm
ON pm.tenant_id=m.tenant_id AND pm.user_id=m.user_id AND pm.project_id=p AND pm.active
WHERE m.tenant_id=t AND m.user_id=fea.context_principal() AND m.active
AND fea.role_allows(m.role,a)
AND (m.role IN ('owner','admin') OR fea.role_allows(pm.role,a))) $$;

DROP POLICY scope_access ON fea.projects;

CREATE POLICY scoped_read ON fea.projects FOR SELECT USING (EXISTS(SELECT 1 FROM
unnest(ARRAY['analysis:cancel','analysis:cancel:any','analysis:submit','model:read','model:write','optimization:run','project:manage','proposal:apply','results:export','results:read'])
a WHERE fea.can_project(tenant_id,id,a)));

CREATE POLICY scoped_insert ON fea.projects FOR INSERT WITH CHECK
(fea.can_project(tenant_id,id,'project:manage') AND created_by=fea.context_principal());

CREATE POLICY scoped_update ON fea.projects FOR UPDATE USING
(fea.can_project(tenant_id,id,'project:manage')) WITH CHECK
(fea.can_project(tenant_id,id,'project:manage'));

CREATE POLICY scoped_delete ON fea.projects FOR DELETE USING
(fea.can_project(tenant_id,id,'project:manage'));

DROP POLICY scope_access ON fea.models;

CREATE POLICY scoped_read ON fea.models FOR SELECT USING
(fea.can_project(tenant_id,project_id,'model:read'));

CREATE POLICY scoped_insert ON fea.models FOR INSERT WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'));

CREATE POLICY scoped_update ON fea.models FOR UPDATE USING
(fea.can_project(tenant_id,project_id,'model:write')) WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'));

CREATE POLICY scoped_delete ON fea.models FOR DELETE USING
(fea.can_project(tenant_id,project_id,'model:write'));

DROP POLICY scope_access ON fea.model_branches;

CREATE POLICY scoped_read ON fea.model_branches FOR SELECT USING
(fea.can_project(tenant_id,project_id,'model:read'));

CREATE POLICY scoped_insert ON fea.model_branches FOR INSERT WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'));

CREATE POLICY scoped_update ON fea.model_branches FOR UPDATE USING
(fea.can_project(tenant_id,project_id,'model:write')) WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'));

CREATE POLICY scoped_delete ON fea.model_branches FOR DELETE USING
(fea.can_project(tenant_id,project_id,'model:write'));

DROP POLICY scope_access ON fea.model_drafts;

CREATE POLICY scoped_read ON fea.model_drafts FOR SELECT USING
(fea.can_project(tenant_id,project_id,'model:read'));

CREATE POLICY scoped_insert ON fea.model_drafts FOR INSERT WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'));

CREATE POLICY scoped_update ON fea.model_drafts FOR UPDATE USING
(fea.can_project(tenant_id,project_id,'model:write')) WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'));

CREATE POLICY scoped_delete ON fea.model_drafts FOR DELETE USING
(fea.can_project(tenant_id,project_id,'model:write'));

DROP POLICY scope_access ON fea.model_revisions;

CREATE POLICY scoped_read ON fea.model_revisions FOR SELECT USING
(fea.can_project(tenant_id,project_id,'model:read'));

CREATE POLICY scoped_insert ON fea.model_revisions FOR INSERT WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write') AND created_by=fea.context_principal());

CREATE POLICY scoped_update ON fea.model_revisions FOR UPDATE USING
(fea.can_project(tenant_id,project_id,'model:write')) WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'));

CREATE POLICY scoped_delete ON fea.model_revisions FOR DELETE USING
(fea.can_project(tenant_id,project_id,'model:write'));

UPDATE fea.alembic_version SET version_num='0003_identity_authorization' WHERE fea.alembic_version.version_num = '0002_model_storage';

-- Running upgrade 0003_identity_authorization -> 0004_revision_publication

ALTER TABLE fea.projects ADD COLUMN deleted_at timestamptz;

ALTER TABLE fea.models ADD COLUMN deleted_at timestamptz;

ALTER TABLE fea.model_drafts ADD COLUMN source_profile varchar(100), ADD COLUMN source_bytes bytea, ADD COLUMN base_revision_id uuid;

ALTER TABLE fea.model_drafts ADD CONSTRAINT fk_drafts_base_revision FOREIGN KEY(tenant_id,project_id,model_id,base_revision_id) REFERENCES fea.model_revisions(tenant_id,project_id,model_id,id);

ALTER TABLE fea.model_drafts ADD CONSTRAINT ck_model_drafts_source_bytes CHECK(source_bytes IS NULL OR convert_from(source_bytes,'UTF8')::jsonb=source_json);

ALTER TABLE fea.model_revisions ADD COLUMN publication_metadata jsonb NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE fea.model_revisions ADD CONSTRAINT ck_model_revisions_publication_object CHECK(jsonb_typeof(publication_metadata)='object');

CREATE INDEX ix_revisions_model_history ON fea.model_revisions (tenant_id,project_id,model_id,created_at,id);

DROP POLICY scope_access ON fea.project_memberships;

CREATE POLICY scope_access ON fea.project_memberships
        USING(user_id=fea.context_principal()
          AND (fea.context_tenant() IS NULL OR tenant_id=fea.context_tenant())
          AND (project_id=fea.context_project() OR
            (fea.context_project() IS NULL AND tenant_id=fea.context_tenant())))
        WITH CHECK(user_id=fea.context_principal() AND project_id=fea.context_project()
                   AND tenant_id=fea.context_tenant());

CREATE FUNCTION fea.can_discover_project(t uuid,p uuid) RETURNS boolean
        LANGUAGE sql STABLE AS $$ SELECT fea.context_project() IS NULL
        AND t=fea.context_tenant() AND fea.identity_alive() AND EXISTS(
          SELECT 1 FROM fea.memberships m LEFT JOIN fea.project_memberships pm
          ON pm.tenant_id=m.tenant_id AND pm.user_id=m.user_id AND pm.project_id=p AND pm.active
          WHERE m.tenant_id=t AND m.user_id=fea.context_principal() AND m.active
          AND ((fea.credential_allows(t,p,'model:read') AND fea.role_allows(m.role,'model:read')
            AND (m.role IN ('owner','admin') OR fea.role_allows(pm.role,'model:read')))
            OR (fea.credential_allows(t,p,'project:manage')
                AND m.role IN ('owner','admin')))) $$;

DROP POLICY scoped_read ON fea.projects;

CREATE POLICY scoped_read ON fea.projects FOR SELECT USING(
        (deleted_at IS NULL OR fea.can_project(tenant_id,id,'project:manage')) AND
        (fea.can_discover_project(tenant_id,id) OR EXISTS(SELECT 1 FROM
        unnest(ARRAY['model:read','model:write','analysis:submit','analysis:cancel',
        'analysis:cancel:any','results:read','results:export','proposal:apply',
        'optimization:run','project:manage']) a WHERE fea.can_project(tenant_id,id,a))));

CREATE POLICY model_live ON fea.models AS RESTRICTIVE FOR SELECT USING(deleted_at IS NULL OR fea.can_project(tenant_id,project_id,'model:write'));

CREATE POLICY parent_live ON fea.models AS RESTRICTIVE USING(EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=models.project_id AND p.tenant_id=models.tenant_id AND p.deleted_at IS NULL)) WITH CHECK(EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=models.project_id AND p.tenant_id=models.tenant_id AND p.deleted_at IS NULL));

CREATE POLICY parent_live ON fea.model_branches AS RESTRICTIVE USING(EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=model_branches.project_id AND p.tenant_id=model_branches.tenant_id AND p.deleted_at IS NULL) AND EXISTS(SELECT 1 FROM fea.models m WHERE m.id=model_branches.model_id AND m.project_id=model_branches.project_id AND m.tenant_id=model_branches.tenant_id AND m.deleted_at IS NULL)) WITH CHECK(EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=model_branches.project_id AND p.tenant_id=model_branches.tenant_id AND p.deleted_at IS NULL) AND EXISTS(SELECT 1 FROM fea.models m WHERE m.id=model_branches.model_id AND m.project_id=model_branches.project_id AND m.tenant_id=model_branches.tenant_id AND m.deleted_at IS NULL));

CREATE POLICY parent_live ON fea.model_drafts AS RESTRICTIVE USING(EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=model_drafts.project_id AND p.tenant_id=model_drafts.tenant_id AND p.deleted_at IS NULL) AND EXISTS(SELECT 1 FROM fea.models m WHERE m.id=model_drafts.model_id AND m.project_id=model_drafts.project_id AND m.tenant_id=model_drafts.tenant_id AND m.deleted_at IS NULL)) WITH CHECK(EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=model_drafts.project_id AND p.tenant_id=model_drafts.tenant_id AND p.deleted_at IS NULL) AND EXISTS(SELECT 1 FROM fea.models m WHERE m.id=model_drafts.model_id AND m.project_id=model_drafts.project_id AND m.tenant_id=model_drafts.tenant_id AND m.deleted_at IS NULL));

CREATE POLICY parent_live ON fea.model_revisions AS RESTRICTIVE USING(EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=model_revisions.project_id AND p.tenant_id=model_revisions.tenant_id AND p.deleted_at IS NULL) AND EXISTS(SELECT 1 FROM fea.models m WHERE m.id=model_revisions.model_id AND m.project_id=model_revisions.project_id AND m.tenant_id=model_revisions.tenant_id AND m.deleted_at IS NULL)) WITH CHECK(EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=model_revisions.project_id AND p.tenant_id=model_revisions.tenant_id AND p.deleted_at IS NULL) AND EXISTS(SELECT 1 FROM fea.models m WHERE m.id=model_revisions.model_id AND m.project_id=model_revisions.project_id AND m.tenant_id=model_revisions.tenant_id AND m.deleted_at IS NULL));

DROP POLICY scoped_delete ON fea.projects;

DROP POLICY scoped_delete ON fea.models;

DROP POLICY scoped_delete ON fea.model_branches;

DROP POLICY scoped_delete ON fea.model_drafts;

UPDATE fea.alembic_version SET version_num='0004_revision_publication' WHERE fea.alembic_version.version_num = '0003_identity_authorization';

-- Running upgrade 0004_revision_publication -> 0005_private_artifacts

CREATE TABLE fea.artifacts (
    id uuid NOT NULL, tenant_id uuid NOT NULL, project_id uuid NOT NULL,
    created_by uuid NOT NULL, model_id uuid, revision_id uuid, job_id uuid, attempt_id uuid,
    kind varchar(20) NOT NULL, format varchar(8) NOT NULL, media_type varchar(64) NOT NULL,
    state varchar(20) NOT NULL, storage_key varchar(256) NOT NULL, store_id varchar(128) NOT NULL,
    byte_length bigint, checksum varchar(71), created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_artifacts PRIMARY KEY(id),
    CONSTRAINT uq_artifacts_scope UNIQUE(tenant_id,project_id,id),
    CONSTRAINT uq_artifacts_storage UNIQUE(store_id,storage_key),
    CONSTRAINT fk_artifacts_project FOREIGN KEY(tenant_id,project_id)
      REFERENCES fea.projects(tenant_id,id),
    CONSTRAINT fk_artifacts_creator FOREIGN KEY(tenant_id,created_by)
      REFERENCES fea.memberships(tenant_id,user_id),
    CONSTRAINT fk_artifacts_model FOREIGN KEY(tenant_id,project_id,model_id)
      REFERENCES fea.models(tenant_id,project_id,id),
    CONSTRAINT fk_artifacts_revision FOREIGN KEY(tenant_id,project_id,model_id,revision_id)
      REFERENCES fea.model_revisions(tenant_id,project_id,model_id,id),
    CONSTRAINT ck_artifacts_kind CHECK(
      kind IN ('input','diagnostic','result_field','result_manifest')),
    CONSTRAINT ck_artifacts_format CHECK(format IN ('json','npy','npz','bin')),
    CONSTRAINT ck_artifacts_state CHECK(
      state IN ('uploading','staged','published','failed','corrupt','deleting','deleted')),
    CONSTRAINT ck_artifacts_length CHECK(byte_length IS NULL OR byte_length>=0),
    CONSTRAINT ck_artifacts_checksum CHECK(checksum IS NULL OR checksum ~ '^sha256:[0-9a-f]{64}$'),
    CONSTRAINT ck_artifacts_revision_pair CHECK((model_id IS NULL)=(revision_id IS NULL)),
    CONSTRAINT ck_artifacts_complete CHECK(state NOT IN ('staged','published','corrupt')
      OR (byte_length IS NOT NULL AND checksum IS NOT NULL)),
    CONSTRAINT ck_artifacts_storage_scope CHECK(storage_key ~
      '^[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}[.](json|npy|npz|bin)$'
      AND split_part(storage_key,'/',1)=replace(tenant_id::text,'-','')
      AND split_part(storage_key,'/',2)=replace(project_id::text,'-',''))
    );

CREATE INDEX ix_artifacts_attempt_state ON fea.artifacts(tenant_id,project_id,attempt_id,state,id);

ALTER TABLE fea.artifacts ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.artifacts FORCE ROW LEVEL SECURITY;

CREATE POLICY scoped_read ON fea.artifacts FOR SELECT USING(
    (state='published' AND fea.can_project(tenant_id,project_id,'results:read')) OR
    (created_by=fea.context_principal()
      AND fea.can_project(tenant_id,project_id,'analysis:submit')) OR
    fea.can_project(tenant_id,project_id,'project:manage'));

CREATE POLICY scoped_insert ON fea.artifacts FOR INSERT WITH CHECK(
    state='uploading' AND created_by=fea.context_principal()
    AND fea.can_project(tenant_id,project_id,'analysis:submit'));

CREATE POLICY scoped_update ON fea.artifacts FOR UPDATE USING(
    (created_by=fea.context_principal() AND fea.can_project(tenant_id,project_id,'analysis:submit'))
    OR fea.can_project(tenant_id,project_id,'project:manage')) WITH CHECK(
    (created_by=fea.context_principal() AND fea.can_project(tenant_id,project_id,'analysis:submit'))
    OR fea.can_project(tenant_id,project_id,'project:manage'));

CREATE POLICY parent_live ON fea.artifacts AS RESTRICTIVE USING(
    EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=artifacts.project_id
      AND p.tenant_id=artifacts.tenant_id AND p.deleted_at IS NULL)
    AND (model_id IS NULL OR EXISTS(SELECT 1 FROM fea.models m
      WHERE m.id=artifacts.model_id AND m.project_id=artifacts.project_id
      AND m.tenant_id=artifacts.tenant_id AND m.deleted_at IS NULL)))
    WITH CHECK(EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=artifacts.project_id
      AND p.tenant_id=artifacts.tenant_id AND p.deleted_at IS NULL)
    AND (model_id IS NULL OR EXISTS(SELECT 1 FROM fea.models m
      WHERE m.id=artifacts.model_id AND m.project_id=artifacts.project_id
      AND m.tenant_id=artifacts.tenant_id AND m.deleted_at IS NULL)));

CREATE FUNCTION fea.guard_artifact_update() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(NEW.id,NEW.tenant_id,NEW.project_id,NEW.created_by,NEW.model_id,NEW.revision_id,
        NEW.job_id,NEW.attempt_id,NEW.storage_key,NEW.store_id,NEW.kind,NEW.format,
        NEW.media_type,NEW.created_at)
        IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.project_id,OLD.created_by,OLD.model_id,
        OLD.revision_id,OLD.job_id,OLD.attempt_id,OLD.storage_key,OLD.store_id,OLD.kind,
        OLD.format,OLD.media_type,OLD.created_at)
      THEN RAISE EXCEPTION 'immutable artifact identity' USING ERRCODE='23514'; END IF;
      IF (OLD.checksum IS NOT NULL AND NEW.checksum IS DISTINCT FROM OLD.checksum)
        OR (OLD.byte_length IS NOT NULL AND NEW.byte_length IS DISTINCT FROM OLD.byte_length)
      THEN RAISE EXCEPTION 'immutable artifact content reference' USING ERRCODE='23514'; END IF;
      IF NOT ((OLD.state='uploading' AND NEW.state IN ('staged','failed','deleting')) OR
        (OLD.state='staged' AND NEW.state IN ('published','corrupt','deleting')) OR
        (OLD.state='published' AND NEW.state='corrupt') OR
        (OLD.state IN ('failed','corrupt') AND NEW.state='deleting') OR
        (OLD.state='deleting' AND NEW.state='deleted') OR (OLD.state=NEW.state))
      THEN RAISE EXCEPTION 'invalid artifact lifecycle transition' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

CREATE TRIGGER immutable_artifact BEFORE UPDATE ON fea.artifacts FOR EACH ROW EXECUTE FUNCTION fea.guard_artifact_update();

UPDATE fea.alembic_version SET version_num='0005_private_artifacts' WHERE fea.alembic_version.version_num = '0004_revision_publication';

-- Running upgrade 0005_private_artifacts -> 0006_durable_queue

CREATE TABLE fea.tenant_queue_budgets (
    tenant_id UUID NOT NULL,
    budget_ms BIGINT NOT NULL,
    reserved_ms BIGINT DEFAULT '0' NOT NULL,
    spent_ms BIGINT DEFAULT '0' NOT NULL,
    active_count INTEGER DEFAULT '0' NOT NULL,
    open_count INTEGER DEFAULT '0' NOT NULL,
    active_memory_mib INTEGER DEFAULT '0' NOT NULL,
    concurrency_limit INTEGER NOT NULL,
    memory_limit_mib INTEGER NOT NULL,
    open_limit INTEGER NOT NULL,
    last_claimed_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_tenant_queue_budgets PRIMARY KEY (tenant_id),
    CONSTRAINT ck_tenant_queue_budgets_funds CHECK (budget_ms>0 AND reserved_ms>=0 AND
    spent_ms>=0 AND reserved_ms+spent_ms<=budget_ms),
    CONSTRAINT ck_tenant_queue_budgets_concurrency CHECK (concurrency_limit>0 AND
    active_count>=0 AND active_count<=concurrency_limit),
    CONSTRAINT ck_tenant_queue_budgets_open CHECK (open_limit>0 AND open_count>=0 AND
    open_count<=open_limit),
    CONSTRAINT ck_tenant_queue_budgets_memory CHECK (memory_limit_mib>0 AND active_memory_mib>=0
    AND active_memory_mib<=memory_limit_mib),
    CONSTRAINT fk_tenant_queue_budgets_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES
    fea.tenants (id)
    );

CREATE TABLE fea.project_queue_budgets (
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    budget_ms BIGINT NOT NULL,
    reserved_ms BIGINT DEFAULT '0' NOT NULL,
    spent_ms BIGINT DEFAULT '0' NOT NULL,
    active_count INTEGER DEFAULT '0' NOT NULL,
    open_count INTEGER DEFAULT '0' NOT NULL,
    active_memory_mib INTEGER DEFAULT '0' NOT NULL,
    concurrency_limit INTEGER NOT NULL,
    memory_limit_mib INTEGER NOT NULL,
    open_limit INTEGER NOT NULL,
    last_claimed_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_project_queue_budgets PRIMARY KEY (tenant_id, project_id),
    CONSTRAINT ck_project_queue_budgets_funds CHECK (budget_ms>0 AND reserved_ms>=0 AND
    spent_ms>=0 AND reserved_ms+spent_ms<=budget_ms),
    CONSTRAINT ck_project_queue_budgets_concurrency CHECK (concurrency_limit>0 AND
    active_count>=0 AND active_count<=concurrency_limit),
    CONSTRAINT ck_project_queue_budgets_open CHECK (open_limit>0 AND open_count>=0 AND
    open_count<=open_limit),
    CONSTRAINT ck_project_queue_budgets_memory CHECK (memory_limit_mib>0 AND
    active_memory_mib>=0 AND active_memory_mib<=memory_limit_mib),
    CONSTRAINT fk_queue_budget_project FOREIGN KEY(tenant_id, project_id) REFERENCES
    fea.projects (tenant_id, id)
    );

CREATE TABLE fea.analysis_plans (
    id UUID NOT NULL,
    model_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    created_by UUID NOT NULL,
    plan_hash VARCHAR(71) NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    CONSTRAINT pk_analysis_plans PRIMARY KEY (id),
    CONSTRAINT uq_plan_revision UNIQUE (tenant_id, project_id, revision_id, id),
    CONSTRAINT fk_plan_revision FOREIGN KEY(tenant_id, project_id, model_id, revision_id)
    REFERENCES fea.model_revisions (tenant_id, project_id, model_id, id),
    CONSTRAINT fk_plan_creator FOREIGN KEY(tenant_id, created_by) REFERENCES fea.memberships
    (tenant_id, user_id),
    CONSTRAINT ck_analysis_plans_hash CHECK (plan_hash ~ '^sha256:[a-f0-9]{64}$'),
    CONSTRAINT ck_analysis_plans_payload CHECK (payload->>'plan_id'=id::text AND
    payload->>'plan_hash'=plan_hash AND payload->>'revision_id'=revision_id::text)
    );

CREATE TABLE fea.analysis_jobs (
    id UUID NOT NULL,
    revision_id UUID NOT NULL,
    plan_id UUID NOT NULL,
    plan_hash VARCHAR(71) NOT NULL,
    created_by UUID NOT NULL,
    identity JSONB NOT NULL,
    key_hash VARCHAR(71) NOT NULL,
    request_hash VARCHAR(71) NOT NULL,
    resource_class VARCHAR(20) NOT NULL,
    max_attempts INTEGER NOT NULL,
    wall_ms BIGINT NOT NULL,
    memory_mib INTEGER NOT NULL,
    state VARCHAR(20) DEFAULT 'queued' NOT NULL,
    phase VARCHAR(20),
    attempt_count INTEGER DEFAULT '0' NOT NULL,
    fencing_token BIGINT DEFAULT '0' NOT NULL,
    active_attempt_id UUID,
    event_sequence BIGINT DEFAULT '0' NOT NULL,
    reserved_ms BIGINT NOT NULL,
    spent_ms BIGINT DEFAULT '0' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    available_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    finished_at TIMESTAMP WITH TIME ZONE,
    error_code VARCHAR(64),
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    CONSTRAINT pk_analysis_jobs PRIMARY KEY (id),
    CONSTRAINT uq_jobs_scope UNIQUE (tenant_id, project_id, id),
    CONSTRAINT uq_jobs_revision UNIQUE (tenant_id, project_id, revision_id, id),
    CONSTRAINT uq_job_key UNIQUE (tenant_id, project_id, created_by, key_hash),
    CONSTRAINT fk_job_plan FOREIGN KEY(tenant_id, project_id, revision_id, plan_id) REFERENCES
    fea.analysis_plans (tenant_id, project_id, revision_id, id),
    CONSTRAINT fk_job_creator FOREIGN KEY(tenant_id, created_by) REFERENCES fea.memberships
    (tenant_id, user_id),
    CONSTRAINT ck_analysis_jobs_state CHECK (state IN
    ('queued','running','retry_wait','cancel_requested','cancelled','failed','succeeded')),
    CONSTRAINT ck_analysis_jobs_limits CHECK (resource_class IN ('interactive','batch') AND
    max_attempts BETWEEN 1 AND 3 AND attempt_count BETWEEN 0 AND max_attempts AND
    fencing_token=attempt_count AND wall_ms>0 AND memory_mib>0 AND reserved_ms>=0 AND
    spent_ms>=0 AND reserved_ms+spent_ms<=wall_ms*max_attempts),
    CONSTRAINT ck_analysis_jobs_lifecycle CHECK ((state IN
    ('running','cancel_requested'))=(active_attempt_id IS NOT NULL) AND (state IN
    ('succeeded','failed','cancelled'))=(finished_at IS NOT NULL))
    );

CREATE INDEX ix_jobs_ready ON fea.analysis_jobs (state, available_at, tenant_id, project_id,
    created_at);

CREATE TABLE fea.job_attempts (
    id UUID NOT NULL,
    job_id UUID NOT NULL,
    ordinal INTEGER NOT NULL,
    fencing_token BIGINT NOT NULL,
    worker_id UUID NOT NULL,
    state VARCHAR(20) NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL,
    heartbeat_at TIMESTAMP WITH TIME ZONE NOT NULL,
    lease_expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    deadline_at TIMESTAMP WITH TIME ZONE NOT NULL,
    finished_at TIMESTAMP WITH TIME ZONE,
    charged_ms BIGINT DEFAULT '0' NOT NULL,
    error_code VARCHAR(64),
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    CONSTRAINT pk_job_attempts PRIMARY KEY (id),
    CONSTRAINT uq_attempt_scope UNIQUE (tenant_id, project_id, job_id, id),
    CONSTRAINT uq_attempt_ordinal UNIQUE (job_id, ordinal),
    CONSTRAINT fk_attempt_job FOREIGN KEY(tenant_id, project_id, job_id) REFERENCES
    fea.analysis_jobs (tenant_id, project_id, id),
    CONSTRAINT ck_job_attempts_limits CHECK (ordinal>0 AND fencing_token=ordinal AND
    charged_ms>=0 AND lease_expires_at<=deadline_at AND started_at<deadline_at),
    CONSTRAINT ck_job_attempts_state CHECK (state IN
    ('running','failed','expired','cancelled','succeeded') AND (state='running')=(finished_at IS
    NULL))
    );

CREATE TABLE fea.job_events (
    job_id UUID NOT NULL,
    sequence BIGINT NOT NULL,
    attempt_id UUID,
    state VARCHAR(20) NOT NULL,
    phase VARCHAR(20),
    code VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    CONSTRAINT pk_job_events PRIMARY KEY (job_id, sequence),
    CONSTRAINT fk_event_job FOREIGN KEY(tenant_id, project_id, job_id) REFERENCES
    fea.analysis_jobs (tenant_id, project_id, id),
    CONSTRAINT fk_event_attempt FOREIGN KEY(tenant_id, project_id, job_id, attempt_id)
    REFERENCES fea.job_attempts (tenant_id, project_id, job_id, id),
    CONSTRAINT ck_job_events_sequence CHECK (sequence>0 AND code ~ '^[A-Z][A-Z0-9_]{0,63}$')
    );

CREATE TABLE fea.queue_budget_ledger (
    id UUID NOT NULL,
    job_id UUID NOT NULL,
    attempt_id UUID,
    code VARCHAR(20) NOT NULL,
    reserved_delta_ms BIGINT NOT NULL,
    spent_delta_ms BIGINT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    CONSTRAINT pk_queue_budget_ledger PRIMARY KEY (id),
    CONSTRAINT fk_ledger_job FOREIGN KEY(tenant_id, project_id, job_id) REFERENCES
    fea.analysis_jobs (tenant_id, project_id, id),
    CONSTRAINT fk_ledger_attempt FOREIGN KEY(tenant_id, project_id, job_id, attempt_id)
    REFERENCES fea.job_attempts (tenant_id, project_id, job_id, id),
    CONSTRAINT ck_queue_budget_ledger_entry CHECK (code IN ('RESERVE','CHARGE','REFUND') AND
    spent_delta_ms>=0)
    );

ALTER TABLE fea.artifacts ADD CONSTRAINT fk_artifact_attempt FOREIGN KEY(tenant_id,
    project_id, job_id, attempt_id) REFERENCES fea.job_attempts (tenant_id, project_id, job_id,
    id);

ALTER TABLE fea.artifacts ADD CONSTRAINT fk_artifact_job FOREIGN KEY(tenant_id, project_id,
    revision_id, job_id) REFERENCES fea.analysis_jobs (tenant_id, project_id, revision_id, id);

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT fk_job_active_attempt FOREIGN KEY(tenant_id,
    project_id, id, active_attempt_id) REFERENCES fea.job_attempts (tenant_id, project_id,
    job_id, id);

ALTER TABLE fea.artifacts ADD CONSTRAINT ck_artifacts_job_context CHECK (job_id IS NULL OR
    (revision_id IS NOT NULL AND attempt_id IS NOT NULL));

CREATE INDEX ix_attempts_lease ON fea.job_attempts(state,lease_expires_at,id);

CREATE FUNCTION fea.queue_budget_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF (to_jsonb(NEW)-ARRAY['reserved_ms','spent_ms','active_count','open_count',
        'active_memory_mib','last_claimed_at']) IS DISTINCT FROM
        (to_jsonb(OLD)-ARRAY['reserved_ms','spent_ms','active_count','open_count',
        'active_memory_mib','last_claimed_at'])
      THEN RAISE EXCEPTION 'immutable queue budget identity/policy' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

CREATE FUNCTION fea.is_queue_worker() RETURNS boolean
    LANGUAGE sql STABLE SET search_path=pg_catalog,fea AS $$ SELECT EXISTS(SELECT 1 FROM pg_roles r
      WHERE r.rolname='fea_queue_worker' AND pg_has_role(current_user,r.oid,'MEMBER')) $$;

CREATE FUNCTION fea.queue_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'immutable queue record' USING ERRCODE='23514'; END $$;

CREATE FUNCTION fea.queue_job_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(NEW.id,NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id,NEW.plan_hash,
        NEW.created_by,NEW.identity,NEW.key_hash,NEW.request_hash,NEW.resource_class,
        NEW.max_attempts,NEW.wall_ms,NEW.memory_mib,NEW.created_at)
        IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.project_id,OLD.revision_id,OLD.plan_id,
        OLD.plan_hash,OLD.created_by,OLD.identity,OLD.key_hash,OLD.request_hash,OLD.resource_class,
        OLD.max_attempts,OLD.wall_ms,OLD.memory_mib,OLD.created_at)
      THEN RAISE EXCEPTION 'immutable job execution' USING ERRCODE='23514'; END IF;
      IF NEW.event_sequence<OLD.event_sequence OR NEW.fencing_token<OLD.fencing_token
        OR NEW.attempt_count<OLD.attempt_count OR NEW.spent_ms<OLD.spent_ms
        OR NEW.reserved_ms>OLD.reserved_ms
      THEN RAISE EXCEPTION 'non-monotonic queue update' USING ERRCODE='23514'; END IF;
      IF OLD.state IN ('succeeded','failed','cancelled') OR NEW.state='succeeded'
      THEN RAISE EXCEPTION 'terminal job or result publication unavailable'
        USING ERRCODE='23514'; END IF;
      IF NOT fea.is_queue_worker() AND NOT (
        (OLD.state IN ('queued','retry_wait') AND NEW.state='cancelled') OR
        (OLD.state='running' AND NEW.state='cancel_requested'))
      THEN RAISE EXCEPTION 'worker role required' USING ERRCODE='42501'; END IF;
      IF NOT (OLD.state=NEW.state OR
        (OLD.state='queued' AND NEW.state IN ('running','cancelled','failed')) OR
        (OLD.state='retry_wait' AND NEW.state IN ('queued','cancelled','failed')) OR
        (OLD.state='running' AND NEW.state IN ('cancel_requested','retry_wait','failed')) OR
        (OLD.state='cancel_requested' AND NEW.state IN ('cancelled','failed')))
      THEN RAISE EXCEPTION 'invalid job transition' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

CREATE TRIGGER queue_job_guard BEFORE UPDATE ON fea.analysis_jobs
    FOR EACH ROW EXECUTE FUNCTION fea.queue_job_guard();

CREATE FUNCTION fea.queue_attempt_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(NEW.id,NEW.tenant_id,NEW.project_id,NEW.job_id,NEW.ordinal,NEW.fencing_token,
        NEW.worker_id,NEW.started_at,NEW.deadline_at) IS DISTINCT FROM
        ROW(OLD.id,OLD.tenant_id,OLD.project_id,OLD.job_id,OLD.ordinal,OLD.fencing_token,
        OLD.worker_id,OLD.started_at,OLD.deadline_at) OR OLD.state<>'running'
      THEN RAISE EXCEPTION 'immutable attempt identity' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

CREATE TRIGGER queue_attempt_guard BEFORE UPDATE ON fea.job_attempts
    FOR EACH ROW EXECUTE FUNCTION fea.queue_attempt_guard();

ALTER TABLE fea.analysis_plans ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.analysis_plans FORCE ROW LEVEL SECURITY;

CREATE POLICY queue_worker ON fea.analysis_plans FOR ALL USING(fea.is_queue_worker()) WITH CHECK(fea.is_queue_worker());

CREATE POLICY scoped_queue_read ON fea.analysis_plans FOR SELECT USING(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'model:read') OR fea.can_project(tenant_id,project_id,'results:read')));

CREATE POLICY scoped_queue_insert ON fea.analysis_plans FOR INSERT WITH CHECK(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'analysis:submit') OR fea.can_project(tenant_id,project_id,'analysis:cancel')) AND created_by=fea.context_principal());

CREATE TRIGGER immutable_analysis_plans BEFORE UPDATE OR DELETE ON fea.analysis_plans FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable();

CREATE POLICY queue_parent_live ON fea.analysis_plans AS RESTRICTIVE USING(fea.is_queue_worker() OR (EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=analysis_plans.project_id AND p.tenant_id=analysis_plans.tenant_id AND p.deleted_at IS NULL) AND EXISTS(SELECT 1 FROM fea.models m WHERE m.id=analysis_plans.model_id AND m.tenant_id=analysis_plans.tenant_id AND m.project_id=analysis_plans.project_id AND m.deleted_at IS NULL)));

ALTER TABLE fea.analysis_jobs ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.analysis_jobs FORCE ROW LEVEL SECURITY;

CREATE POLICY queue_worker ON fea.analysis_jobs FOR ALL USING(fea.is_queue_worker()) WITH CHECK(fea.is_queue_worker());

CREATE POLICY scoped_queue_read ON fea.analysis_jobs FOR SELECT USING(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'model:read') OR fea.can_project(tenant_id,project_id,'results:read')));

CREATE POLICY scoped_queue_insert ON fea.analysis_jobs FOR INSERT WITH CHECK(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'analysis:submit') OR fea.can_project(tenant_id,project_id,'analysis:cancel')) AND created_by=fea.context_principal() AND identity->>'principal_id'=created_by::text);

CREATE POLICY scoped_queue_update ON fea.analysis_jobs FOR UPDATE USING(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'analysis:submit') OR fea.can_project(tenant_id,project_id,'analysis:cancel')) AND (created_by=fea.context_principal() OR fea.can_project(tenant_id,project_id,'analysis:cancel:any'))) WITH CHECK(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'analysis:submit') OR fea.can_project(tenant_id,project_id,'analysis:cancel')) AND (created_by=fea.context_principal() OR fea.can_project(tenant_id,project_id,'analysis:cancel:any')));

CREATE POLICY queue_parent_live ON fea.analysis_jobs AS RESTRICTIVE USING(fea.is_queue_worker() OR (EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=analysis_jobs.project_id AND p.tenant_id=analysis_jobs.tenant_id AND p.deleted_at IS NULL) AND EXISTS(SELECT 1 FROM fea.analysis_plans p WHERE p.id=analysis_jobs.plan_id AND p.tenant_id=analysis_jobs.tenant_id AND p.project_id=analysis_jobs.project_id)));

ALTER TABLE fea.job_attempts ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.job_attempts FORCE ROW LEVEL SECURITY;

CREATE POLICY queue_worker ON fea.job_attempts FOR ALL USING(fea.is_queue_worker()) WITH CHECK(fea.is_queue_worker());

CREATE POLICY scoped_queue_read ON fea.job_attempts FOR SELECT USING(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'model:read') OR fea.can_project(tenant_id,project_id,'results:read')));

CREATE POLICY queue_parent_live ON fea.job_attempts AS RESTRICTIVE USING(fea.is_queue_worker() OR (EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=job_attempts.project_id AND p.tenant_id=job_attempts.tenant_id AND p.deleted_at IS NULL) AND EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=job_attempts.job_id AND j.tenant_id=job_attempts.tenant_id AND j.project_id=job_attempts.project_id)));

ALTER TABLE fea.job_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.job_events FORCE ROW LEVEL SECURITY;

CREATE POLICY queue_worker ON fea.job_events FOR ALL USING(fea.is_queue_worker()) WITH CHECK(fea.is_queue_worker());

CREATE POLICY scoped_queue_read ON fea.job_events FOR SELECT USING(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'model:read') OR fea.can_project(tenant_id,project_id,'results:read')));

CREATE POLICY scoped_queue_insert ON fea.job_events FOR INSERT WITH CHECK(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'analysis:submit') OR fea.can_project(tenant_id,project_id,'analysis:cancel')));

CREATE TRIGGER immutable_job_events BEFORE UPDATE OR DELETE ON fea.job_events FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable();

CREATE POLICY queue_parent_live ON fea.job_events AS RESTRICTIVE USING(fea.is_queue_worker() OR (EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=job_events.project_id AND p.tenant_id=job_events.tenant_id AND p.deleted_at IS NULL) AND EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=job_events.job_id AND j.tenant_id=job_events.tenant_id AND j.project_id=job_events.project_id)));

ALTER TABLE fea.queue_budget_ledger ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.queue_budget_ledger FORCE ROW LEVEL SECURITY;

CREATE POLICY queue_worker ON fea.queue_budget_ledger FOR ALL USING(fea.is_queue_worker()) WITH CHECK(fea.is_queue_worker());

CREATE POLICY scoped_queue_read ON fea.queue_budget_ledger FOR SELECT USING(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'model:read') OR fea.can_project(tenant_id,project_id,'results:read')));

CREATE POLICY scoped_queue_insert ON fea.queue_budget_ledger FOR INSERT WITH CHECK(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'analysis:submit') OR fea.can_project(tenant_id,project_id,'analysis:cancel')));

CREATE TRIGGER immutable_queue_budget_ledger BEFORE UPDATE OR DELETE ON fea.queue_budget_ledger FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable();

CREATE POLICY queue_parent_live ON fea.queue_budget_ledger AS RESTRICTIVE USING(fea.is_queue_worker() OR (EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=queue_budget_ledger.project_id AND p.tenant_id=queue_budget_ledger.tenant_id AND p.deleted_at IS NULL) AND EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=queue_budget_ledger.job_id AND j.tenant_id=queue_budget_ledger.tenant_id AND j.project_id=queue_budget_ledger.project_id)));

ALTER TABLE fea.tenant_queue_budgets ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.tenant_queue_budgets FORCE ROW LEVEL SECURITY;

CREATE POLICY queue_worker ON fea.tenant_queue_budgets FOR ALL USING(fea.is_queue_worker()) WITH CHECK(fea.is_queue_worker());

CREATE POLICY scoped_queue_read ON fea.tenant_queue_budgets FOR SELECT USING(tenant_id=fea.context_tenant() AND (fea.can_project(tenant_id,fea.context_project(),'analysis:submit') OR fea.can_project(tenant_id,fea.context_project(),'analysis:cancel')));

CREATE POLICY scoped_queue_insert ON fea.tenant_queue_budgets FOR INSERT WITH CHECK(tenant_id=fea.context_tenant() AND (fea.can_project(tenant_id,fea.context_project(),'analysis:submit') OR fea.can_project(tenant_id,fea.context_project(),'analysis:cancel')));

CREATE TRIGGER queue_budget_guard BEFORE UPDATE ON fea.tenant_queue_budgets FOR EACH ROW EXECUTE FUNCTION fea.queue_budget_guard();

CREATE POLICY scoped_queue_update ON fea.tenant_queue_budgets FOR UPDATE USING(tenant_id=fea.context_tenant() AND (fea.can_project(tenant_id,fea.context_project(),'analysis:submit') OR fea.can_project(tenant_id,fea.context_project(),'analysis:cancel'))) WITH CHECK(tenant_id=fea.context_tenant() AND (fea.can_project(tenant_id,fea.context_project(),'analysis:submit') OR fea.can_project(tenant_id,fea.context_project(),'analysis:cancel')));

ALTER TABLE fea.project_queue_budgets ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.project_queue_budgets FORCE ROW LEVEL SECURITY;

CREATE POLICY queue_worker ON fea.project_queue_budgets FOR ALL USING(fea.is_queue_worker()) WITH CHECK(fea.is_queue_worker());

CREATE POLICY scoped_queue_read ON fea.project_queue_budgets FOR SELECT USING(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'analysis:submit') OR fea.can_project(tenant_id,project_id,'analysis:cancel')));

CREATE POLICY scoped_queue_insert ON fea.project_queue_budgets FOR INSERT WITH CHECK(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'analysis:submit') OR fea.can_project(tenant_id,project_id,'analysis:cancel')));

CREATE TRIGGER queue_budget_guard BEFORE UPDATE ON fea.project_queue_budgets FOR EACH ROW EXECUTE FUNCTION fea.queue_budget_guard();

CREATE POLICY scoped_queue_update ON fea.project_queue_budgets FOR UPDATE USING(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'analysis:submit') OR fea.can_project(tenant_id,project_id,'analysis:cancel'))) WITH CHECK(tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND (fea.can_project(tenant_id,project_id,'analysis:submit') OR fea.can_project(tenant_id,project_id,'analysis:cancel')));

CREATE POLICY queue_parent_live ON fea.project_queue_budgets AS RESTRICTIVE USING(fea.is_queue_worker() OR (EXISTS(SELECT 1 FROM fea.projects p WHERE p.id=project_queue_budgets.project_id AND p.tenant_id=project_queue_budgets.tenant_id AND p.deleted_at IS NULL)));

UPDATE fea.alembic_version SET version_num='0006_durable_queue' WHERE fea.alembic_version.version_num = '0005_private_artifacts';

-- Running upgrade 0006_durable_queue -> 0007_atomic_results

CREATE TABLE fea.result_sets (
      id UUID NOT NULL, job_id UUID NOT NULL, revision_id UUID NOT NULL, plan_id UUID NOT NULL,
      attempt_id UUID NOT NULL, fencing_token BIGINT NOT NULL, quality VARCHAR(20) NOT NULL,
      manifest_id UUID NOT NULL, fields_id UUID NOT NULL, raw_id UUID NOT NULL,
      payload JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL,
      tenant_id UUID NOT NULL, project_id UUID NOT NULL,
      CONSTRAINT pk_result_sets PRIMARY KEY(id),
      CONSTRAINT uq_result_job UNIQUE(job_id),
      CONSTRAINT uq_result_scope UNIQUE(tenant_id,project_id,id),
      CONSTRAINT fk_result_job FOREIGN KEY(tenant_id,project_id,revision_id,job_id)
        REFERENCES fea.analysis_jobs(tenant_id,project_id,revision_id,id),
      CONSTRAINT fk_result_plan FOREIGN KEY(tenant_id,project_id,revision_id,plan_id)
        REFERENCES fea.analysis_plans(tenant_id,project_id,revision_id,id),
      CONSTRAINT fk_result_attempt FOREIGN KEY(tenant_id,project_id,job_id,attempt_id)
        REFERENCES fea.job_attempts(tenant_id,project_id,job_id,id),
      CONSTRAINT fk_result_manifest_id FOREIGN KEY(tenant_id,project_id,manifest_id)
        REFERENCES fea.artifacts(tenant_id,project_id,id),
      CONSTRAINT fk_result_fields_id FOREIGN KEY(tenant_id,project_id,fields_id)
        REFERENCES fea.artifacts(tenant_id,project_id,id),
      CONSTRAINT fk_result_raw_id FOREIGN KEY(tenant_id,project_id,raw_id)
        REFERENCES fea.artifacts(tenant_id,project_id,id),
      CONSTRAINT ck_result_sets_quality CHECK(quality IN ('passed','warning') AND fencing_token>0),
      CONSTRAINT ck_result_sets_payload CHECK(
        (payload->>'result_id') IS NOT DISTINCT FROM id::text AND
        (payload->>'job_id') IS NOT DISTINCT FROM job_id::text AND
        (payload->>'quality') IS NOT DISTINCT FROM quality)
    );

ALTER TABLE fea.result_sets ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.result_sets FORCE ROW LEVEL SECURITY;

CREATE POLICY result_read ON fea.result_sets FOR SELECT USING(
      fea.is_queue_worker() OR fea.can_project(tenant_id,project_id,'results:read'));

CREATE POLICY result_insert ON fea.result_sets FOR INSERT
      WITH CHECK(fea.is_queue_worker());

CREATE POLICY result_parent_live ON fea.result_sets AS RESTRICTIVE USING(
      fea.is_queue_worker() OR EXISTS(SELECT 1 FROM fea.analysis_jobs j
        WHERE j.id=result_sets.job_id AND j.tenant_id=result_sets.tenant_id
        AND j.project_id=result_sets.project_id AND j.state='succeeded'));

CREATE TRIGGER immutable_result BEFORE UPDATE OR DELETE ON fea.result_sets
      FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable();

CREATE POLICY result_worker_read ON fea.artifacts FOR SELECT
      USING(fea.is_queue_worker() AND job_id IS NOT NULL);

CREATE POLICY result_worker_update ON fea.artifacts FOR UPDATE
      USING(fea.is_queue_worker() AND job_id IS NOT NULL)
      WITH CHECK(fea.is_queue_worker() AND job_id IS NOT NULL);

DROP POLICY parent_live ON fea.artifacts;

CREATE POLICY parent_live ON fea.artifacts AS RESTRICTIVE USING(
      fea.is_queue_worker() OR (EXISTS(SELECT 1 FROM fea.projects p
        WHERE p.id=artifacts.project_id AND p.tenant_id=artifacts.tenant_id
        AND p.deleted_at IS NULL) AND (model_id IS NULL OR EXISTS(SELECT 1 FROM fea.models m
        WHERE m.id=artifacts.model_id AND m.project_id=artifacts.project_id
        AND m.tenant_id=artifacts.tenant_id AND m.deleted_at IS NULL))));

CREATE FUNCTION fea.result_insert_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE j fea.analysis_jobs; a fea.job_attempts; x fea.artifacts; ref jsonb;
    BEGIN
      SELECT * INTO j FROM fea.analysis_jobs WHERE id=NEW.job_id FOR NO KEY UPDATE;
      SELECT * INTO a FROM fea.job_attempts WHERE id=NEW.attempt_id FOR NO KEY UPDATE;
      IF NOT fea.is_queue_worker() OR j.id IS NULL OR a.id IS NULL OR
        ROW(j.tenant_id,j.project_id,j.revision_id,j.plan_id,j.active_attempt_id,j.fencing_token)
        IS DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id,
          NEW.attempt_id,NEW.fencing_token) OR j.state NOT IN ('running','cancel_requested')
        OR a.job_id<>j.id OR a.fencing_token<>NEW.fencing_token OR a.state<>'running'
        OR a.lease_expires_at<=clock_timestamp() OR a.deadline_at<=clock_timestamp()
      THEN RAISE EXCEPTION 'result ownership lost' USING ERRCODE='23514'; END IF;
      IF NEW.manifest_id=NEW.fields_id OR NEW.manifest_id=NEW.raw_id OR NEW.fields_id=NEW.raw_id
      THEN RAISE EXCEPTION 'distinct result artifacts required' USING ERRCODE='23514'; END IF;
      FOR x IN SELECT * FROM fea.artifacts
        WHERE id IN (NEW.manifest_id,NEW.fields_id,NEW.raw_id) FOR UPDATE LOOP
        ref := CASE WHEN x.id=NEW.manifest_id THEN NEW.payload->'manifest_artifact'
          WHEN x.id=NEW.fields_id THEN NEW.payload->'fields_artifact'
          ELSE NEW.payload->'raw_artifact' END;
        IF ROW(x.tenant_id,x.project_id,x.revision_id,x.job_id,x.attempt_id,x.created_by)
          IS DISTINCT FROM ROW(j.tenant_id,j.project_id,j.revision_id,j.id,a.id,j.created_by)
          OR x.state<>'staged' OR (ref->>'artifact_id') IS DISTINCT FROM x.id::text
          OR (ref->>'checksum') IS DISTINCT FROM x.checksum
          OR (ref->>'byte_length') IS DISTINCT FROM x.byte_length::text
        THEN RAISE EXCEPTION 'invalid result artifact' USING ERRCODE='23514'; END IF;
      END LOOP;
      RETURN NEW;
    END $$;

CREATE TRIGGER result_insert_guard BEFORE INSERT ON fea.result_sets
      FOR EACH ROW EXECUTE FUNCTION fea.result_insert_guard();

CREATE FUNCTION fea.result_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a
        ON a.job_id=j.id AND a.id=NEW.attempt_id WHERE j.id=NEW.job_id AND j.state='succeeded'
        AND j.active_attempt_id IS NULL AND j.reserved_ms=0 AND j.error_code IS NULL
        AND a.state='succeeded' AND a.fencing_token=NEW.fencing_token
        AND a.lease_expires_at>clock_timestamp() AND a.deadline_at>clock_timestamp())
        OR (SELECT count(*) FROM fea.artifacts WHERE
          id IN (NEW.manifest_id,NEW.fields_id,NEW.raw_id) AND state='published')<>3
      THEN RAISE EXCEPTION 'incomplete result publication' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

CREATE CONSTRAINT TRIGGER result_commit_guard AFTER INSERT ON fea.result_sets
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.result_commit_guard();

CREATE FUNCTION fea.job_artifact_publication_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.job_id IS NOT NULL AND OLD.state='staged' AND NEW.state='published'
        AND (NOT fea.is_queue_worker() OR NOT EXISTS(SELECT 1 FROM fea.result_sets r
          WHERE r.job_id=NEW.job_id AND r.attempt_id=NEW.attempt_id
          AND NEW.id IN (r.manifest_id,r.fields_id,r.raw_id)))
      THEN RAISE EXCEPTION 'job artifact requires fenced result' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

CREATE TRIGGER job_artifact_publication_guard BEFORE UPDATE ON fea.artifacts
      FOR EACH ROW EXECUTE FUNCTION fea.job_artifact_publication_guard();

CREATE OR REPLACE FUNCTION fea.queue_job_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(NEW.id,NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id,NEW.plan_hash,
        NEW.created_by,NEW.identity,NEW.key_hash,NEW.request_hash,NEW.resource_class,
        NEW.max_attempts,NEW.wall_ms,NEW.memory_mib,NEW.created_at)
        IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.project_id,OLD.revision_id,OLD.plan_id,
        OLD.plan_hash,OLD.created_by,OLD.identity,OLD.key_hash,OLD.request_hash,OLD.resource_class,
        OLD.max_attempts,OLD.wall_ms,OLD.memory_mib,OLD.created_at)
      THEN RAISE EXCEPTION 'immutable job execution' USING ERRCODE='23514'; END IF;
      IF NEW.event_sequence<OLD.event_sequence OR NEW.fencing_token<OLD.fencing_token
        OR NEW.attempt_count<OLD.attempt_count OR NEW.spent_ms<OLD.spent_ms
        OR NEW.reserved_ms>OLD.reserved_ms
      THEN RAISE EXCEPTION 'non-monotonic queue update' USING ERRCODE='23514'; END IF;
      IF OLD.state IN ('succeeded','failed','cancelled')
      THEN RAISE EXCEPTION 'terminal job immutable' USING ERRCODE='23514'; END IF;
      IF NEW.state='succeeded' AND (NOT fea.is_queue_worker() OR NOT EXISTS(
        SELECT 1 FROM fea.result_sets r WHERE r.job_id=OLD.id
          AND r.attempt_id=OLD.active_attempt_id AND r.fencing_token=OLD.fencing_token))
      THEN RAISE EXCEPTION 'fenced result required' USING ERRCODE='23514'; END IF;
      IF NOT fea.is_queue_worker() AND NOT (
        (OLD.state IN ('queued','retry_wait') AND NEW.state='cancelled') OR
        (OLD.state='running' AND NEW.state='cancel_requested'))
      THEN RAISE EXCEPTION 'worker role required' USING ERRCODE='42501'; END IF;
      IF NOT (OLD.state=NEW.state OR
        (OLD.state='queued' AND NEW.state IN ('running','cancelled','failed')) OR
        (OLD.state='retry_wait' AND NEW.state IN ('queued','cancelled','failed')) OR
        (OLD.state='running' AND NEW.state IN
          ('cancel_requested','retry_wait','failed','succeeded')) OR
        (OLD.state='cancel_requested' AND NEW.state IN ('cancelled','failed','succeeded')))
      THEN RAISE EXCEPTION 'invalid queue transition' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

UPDATE fea.alembic_version SET version_num='0007_atomic_results' WHERE fea.alembic_version.version_num = '0006_durable_queue';

-- Running upgrade 0007_atomic_results -> 0008_query_indexes

CREATE INDEX ix_jobs_history ON fea.analysis_jobs (tenant_id, project_id, created_at, id);

UPDATE fea.alembic_version SET version_num='0008_query_indexes' WHERE fea.alembic_version.version_num = '0007_atomic_results';

-- Running upgrade 0008_query_indexes -> 0009_runtime_services

CREATE TABLE fea.runtime_services (
    id UUID NOT NULL, 
    component VARCHAR(16) NOT NULL, 
    store_id VARCHAR(80) NOT NULL, 
    registry_hash VARCHAR(71) NOT NULL, 
    heartbeat_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    CONSTRAINT pk_runtime_services PRIMARY KEY (id), 
    CONSTRAINT ck_runtime_services_component CHECK (component IN ('worker','scheduler')), 
    CONSTRAINT ck_runtime_services_expiry CHECK (expires_at > heartbeat_at)
);

ALTER TABLE fea.runtime_services ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.runtime_services FORCE ROW LEVEL SECURITY;

REVOKE ALL ON fea.runtime_services FROM PUBLIC;

CREATE POLICY service_read ON fea.runtime_services FOR SELECT USING (true);

CREATE POLICY service_insert ON fea.runtime_services FOR INSERT WITH CHECK (fea.is_queue_worker());

CREATE POLICY service_update ON fea.runtime_services FOR UPDATE USING (fea.is_queue_worker()) WITH CHECK (fea.is_queue_worker());

CREATE POLICY service_delete ON fea.runtime_services FOR DELETE USING (fea.is_queue_worker());

UPDATE fea.alembic_version SET version_num='0009_runtime_services' WHERE fea.alembic_version.version_num = '0008_query_indexes';

-- Running upgrade 0009_runtime_services -> 0010_lifecycle

CREATE TABLE fea.result_tombstones (
            result_id UUID PRIMARY KEY, tenant_id UUID NOT NULL, project_id UUID NOT NULL,
            created_by UUID NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            manifest_id UUID NOT NULL, fields_id UUID NOT NULL, raw_id UUID NOT NULL,
            FOREIGN KEY(tenant_id,project_id,result_id)
                REFERENCES fea.result_sets(tenant_id,project_id,id),
            FOREIGN KEY(tenant_id,created_by)
                REFERENCES fea.memberships(tenant_id,user_id),
            FOREIGN KEY(tenant_id,project_id,manifest_id)
                REFERENCES fea.artifacts(tenant_id,project_id,id),
            FOREIGN KEY(tenant_id,project_id,fields_id)
                REFERENCES fea.artifacts(tenant_id,project_id,id),
            FOREIGN KEY(tenant_id,project_id,raw_id)
                REFERENCES fea.artifacts(tenant_id,project_id,id));

ALTER TABLE fea.result_tombstones ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.result_tombstones FORCE ROW LEVEL SECURITY;

REVOKE ALL ON fea.result_tombstones FROM PUBLIC;

CREATE POLICY tombstone_read ON fea.result_tombstones FOR SELECT USING(
            fea.is_queue_worker() OR fea.can_project(tenant_id,project_id,'results:read'));

CREATE POLICY tombstone_insert ON fea.result_tombstones FOR INSERT WITH CHECK(
            fea.can_project(tenant_id,project_id,'project:manage') AND
            created_by::text=current_setting('fea.principal_id',true));

CREATE FUNCTION fea.guard_result_tombstone() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              IF NOT EXISTS(SELECT 1 FROM fea.result_sets r WHERE r.id=NEW.result_id
                AND ROW(r.tenant_id,r.project_id,r.manifest_id,r.fields_id,r.raw_id)
                IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.manifest_id,
                  NEW.fields_id,NEW.raw_id))
              THEN RAISE EXCEPTION 'result tombstone reference differs'
                USING ERRCODE='23514'; END IF;
              RETURN NEW;
            END $$;

CREATE TRIGGER tombstone_reference BEFORE INSERT ON fea.result_tombstones
            FOR EACH ROW EXECUTE FUNCTION fea.guard_result_tombstone();

CREATE TRIGGER immutable_tombstone BEFORE UPDATE OR DELETE ON fea.result_tombstones
            FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable();

CREATE POLICY result_not_deleted ON fea.result_sets AS RESTRICTIVE FOR SELECT USING(
            fea.is_queue_worker() OR NOT EXISTS(SELECT 1 FROM fea.result_tombstones t
                WHERE t.result_id=result_sets.id));

CREATE POLICY artifact_result_not_deleted ON fea.artifacts
            AS RESTRICTIVE FOR SELECT USING(
            fea.is_queue_worker() OR NOT EXISTS(SELECT 1 FROM fea.result_tombstones t
                WHERE t.tenant_id=artifacts.tenant_id AND t.project_id=artifacts.project_id
                AND artifacts.id IN (t.manifest_id,t.fields_id,t.raw_id)));

CREATE TABLE fea.maintenance_audit (
            id UUID PRIMARY KEY, action VARCHAR(24) NOT NULL,
            tenant_id UUID, project_id UUID, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            details JSONB NOT NULL, CHECK(jsonb_typeof(details)='object'));

ALTER TABLE fea.maintenance_audit ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.maintenance_audit FORCE ROW LEVEL SECURITY;

REVOKE ALL ON fea.maintenance_audit FROM PUBLIC;

CREATE TRIGGER immutable_maintenance_audit BEFORE UPDATE OR DELETE
            ON fea.maintenance_audit
            FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable();

UPDATE fea.alembic_version SET version_num='0010_lifecycle' WHERE fea.alembic_version.version_num = '0009_runtime_services';

-- Running upgrade 0010_lifecycle -> 0011_model_proposals

CREATE TABLE fea.model_proposals (
        id UUID PRIMARY KEY, tenant_id UUID NOT NULL, project_id UUID NOT NULL,
        model_id UUID NOT NULL, branch_id UUID NOT NULL, base_revision_id UUID NOT NULL,
        created_by UUID NOT NULL, created_at TIMESTAMPTZ NOT NULL,
        proposal_hash VARCHAR(71) NOT NULL, payload JSONB NOT NULL,
        CONSTRAINT uq_proposal_scope UNIQUE(tenant_id,project_id,id),
        CONSTRAINT fk_proposal_branch FOREIGN KEY(tenant_id,project_id,model_id,branch_id)
          REFERENCES fea.model_branches(tenant_id,project_id,model_id,id),
        CONSTRAINT fk_proposal_base FOREIGN KEY(tenant_id,project_id,model_id,base_revision_id)
          REFERENCES fea.model_revisions(tenant_id,project_id,model_id,id),
        CONSTRAINT fk_proposal_creator FOREIGN KEY(tenant_id,created_by)
          REFERENCES fea.memberships(tenant_id,user_id),
        CONSTRAINT ck_model_proposals_payload_object CHECK(jsonb_typeof(payload)='object'));

CREATE TABLE fea.proposal_applications (
        proposal_id UUID PRIMARY KEY, tenant_id UUID NOT NULL, project_id UUID NOT NULL,
        model_id UUID NOT NULL, revision_id UUID NOT NULL, applied_by UUID NOT NULL,
        key_hash VARCHAR(71) NOT NULL, payload JSONB NOT NULL,
        CONSTRAINT uq_proposal_apply_key UNIQUE(tenant_id,project_id,applied_by,key_hash),
        CONSTRAINT fk_application_proposal FOREIGN KEY(tenant_id,project_id,proposal_id)
          REFERENCES fea.model_proposals(tenant_id,project_id,id),
        CONSTRAINT fk_application_revision FOREIGN KEY(tenant_id,project_id,model_id,revision_id)
          REFERENCES fea.model_revisions(tenant_id,project_id,model_id,id),
        CONSTRAINT fk_application_actor FOREIGN KEY(tenant_id,applied_by)
          REFERENCES fea.memberships(tenant_id,user_id),
        CONSTRAINT ck_proposal_applications_payload_object
          CHECK(jsonb_typeof(payload)='object'));

CREATE FUNCTION fea.proposal_visible(t uuid,p uuid,m uuid) RETURNS boolean
        LANGUAGE sql STABLE AS $$ SELECT fea.can_project(t,p,'model:read')
          AND EXISTS(SELECT 1 FROM fea.models WHERE tenant_id=t AND project_id=p
                     AND id=m AND deleted_at IS NULL) $$;

CREATE FUNCTION fea.guard_proposal_application() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NOT EXISTS(SELECT 1 FROM fea.model_proposals p
            JOIN fea.model_revisions r ON r.id=NEW.revision_id
            WHERE p.id=NEW.proposal_id AND p.tenant_id=NEW.tenant_id
              AND p.project_id=NEW.project_id AND p.model_id=NEW.model_id
              AND r.tenant_id=p.tenant_id AND r.project_id=p.project_id
              AND r.model_id=p.model_id AND r.branch_id=p.branch_id
              AND r.base_revision_id=p.base_revision_id AND r.created_by=NEW.applied_by
              AND r.content_hash=p.payload->>'candidate_hash'
              AND (jsonb_array_length(p.payload->'protected_domains')=0
                   OR fea.can_project(p.tenant_id,p.project_id,'project:manage')))
          THEN RAISE EXCEPTION 'proposal application differs' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE TRIGGER application_reference BEFORE INSERT ON fea.proposal_applications
        FOR EACH ROW EXECUTE FUNCTION fea.guard_proposal_application();

ALTER TABLE fea.model_proposals ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.model_proposals FORCE ROW LEVEL SECURITY;

REVOKE ALL ON fea.model_proposals FROM PUBLIC;

CREATE POLICY proposal_read ON fea.model_proposals FOR SELECT
        USING(fea.proposal_visible(tenant_id,project_id,model_id));

CREATE POLICY proposal_insert ON fea.model_proposals FOR INSERT WITH CHECK(
        fea.proposal_visible(tenant_id,project_id,model_id)
        AND fea.can_project(tenant_id,project_id,'model:write')
        AND created_by=fea.context_principal());

CREATE TRIGGER immutable_proposal BEFORE UPDATE OR DELETE ON fea.model_proposals
        FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable();

ALTER TABLE fea.proposal_applications ENABLE ROW LEVEL SECURITY;

ALTER TABLE fea.proposal_applications FORCE ROW LEVEL SECURITY;

REVOKE ALL ON fea.proposal_applications FROM PUBLIC;

CREATE POLICY proposal_read ON fea.proposal_applications FOR SELECT
        USING(fea.proposal_visible(tenant_id,project_id,model_id));

CREATE POLICY proposal_insert ON fea.proposal_applications FOR INSERT WITH CHECK(
        fea.proposal_visible(tenant_id,project_id,model_id)
        AND fea.can_project(tenant_id,project_id,'proposal:apply')
        AND applied_by=fea.context_principal());

CREATE TRIGGER immutable_proposal BEFORE UPDATE OR DELETE ON fea.proposal_applications
        FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable();

UPDATE fea.alembic_version SET version_num='0011_model_proposals' WHERE fea.alembic_version.version_num = '0010_lifecycle';

-- Running upgrade 0011_model_proposals -> 0012_result_exports

ALTER TABLE fea.analysis_jobs ADD COLUMN kind VARCHAR(20) NOT NULL DEFAULT 'analysis', ADD COLUMN task_payload JSONB, ADD COLUMN task_output JSONB;

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK(
          (kind='analysis' AND task_payload IS NULL AND task_output IS NULL) OR
          (kind='result_export' AND task_payload IS NOT NULL AND
           jsonb_typeof(task_payload)='object' AND (task_output IS NULL OR
           jsonb_typeof(task_output)='object')));

ALTER TABLE fea.artifacts DROP CONSTRAINT ck_artifacts_kind, DROP CONSTRAINT ck_artifacts_format, DROP CONSTRAINT ck_artifacts_storage_scope;

ALTER TABLE fea.artifacts ADD CONSTRAINT ck_artifacts_kind CHECK(kind IN ('input','diagnostic','result_field','result_manifest','result_export'));

ALTER TABLE fea.artifacts ADD CONSTRAINT ck_artifacts_format CHECK(format IN ('json','npy','npz','bin','csv'));

ALTER TABLE fea.artifacts ADD CONSTRAINT ck_artifacts_storage_scope CHECK(storage_key ~
          '^[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}[.](json|npy|npz|bin|csv)$'
          AND split_part(storage_key,'/',1)=replace(tenant_id::text,'-','')
          AND split_part(storage_key,'/',2)=replace(project_id::text,'-',''));

CREATE FUNCTION fea.guard_export_task() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='UPDATE' THEN
            IF ROW(NEW.kind,NEW.task_payload) IS DISTINCT FROM ROW(OLD.kind,OLD.task_payload)
              OR (NEW.task_output IS DISTINCT FROM OLD.task_output AND
                (OLD.task_output IS NOT NULL OR NOT fea.is_queue_worker() OR OLD.state<>'running'))
            THEN RAISE EXCEPTION 'immutable export task' USING ERRCODE='23514'; END IF;
          END IF;
          IF NEW.kind='result_export' AND NOT EXISTS(
            SELECT 1 FROM fea.result_sets r WHERE r.id::text=NEW.task_payload->>'source_result_id'
            AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
              IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
            AND r.payload->'manifest_artifact'->>'checksum'=NEW.task_payload->>'source_manifest_checksum')
          THEN RAISE EXCEPTION 'export source differs' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE TRIGGER a_export_task_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs FOR EACH ROW EXECUTE FUNCTION fea.guard_export_task();

CREATE OR REPLACE FUNCTION fea.queue_job_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF ROW(NEW.id,NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id,NEW.plan_hash,
            NEW.created_by,NEW.identity,NEW.key_hash,NEW.request_hash,NEW.resource_class,
            NEW.max_attempts,NEW.wall_ms,NEW.memory_mib,NEW.created_at)
            IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.project_id,OLD.revision_id,OLD.plan_id,
            OLD.plan_hash,OLD.created_by,OLD.identity,OLD.key_hash,OLD.request_hash,OLD.resource_class,
            OLD.max_attempts,OLD.wall_ms,OLD.memory_mib,OLD.created_at)
          THEN RAISE EXCEPTION 'immutable job execution' USING ERRCODE='23514'; END IF;
          IF NEW.event_sequence<OLD.event_sequence OR NEW.fencing_token<OLD.fencing_token
            OR NEW.attempt_count<OLD.attempt_count OR NEW.spent_ms<OLD.spent_ms
            OR NEW.reserved_ms>OLD.reserved_ms
          THEN RAISE EXCEPTION 'non-monotonic queue update' USING ERRCODE='23514'; END IF;
          IF OLD.state IN ('succeeded','failed','cancelled')
          THEN RAISE EXCEPTION 'terminal job immutable' USING ERRCODE='23514'; END IF;
          IF NEW.state='succeeded' AND (NOT fea.is_queue_worker() OR
            (NEW.kind='analysis' AND NOT EXISTS(SELECT 1 FROM fea.result_sets r WHERE
              r.job_id=OLD.id AND r.attempt_id=OLD.active_attempt_id AND r.fencing_token=OLD.fencing_token)) OR
            (NEW.kind='result_export' AND NOT EXISTS(SELECT 1 FROM fea.artifacts a WHERE
              a.id::text=NEW.task_output->'artifact'->>'artifact_id' AND a.job_id=NEW.id
              AND a.attempt_id=OLD.active_attempt_id AND a.state='published' AND a.kind='result_export'
              AND a.checksum=NEW.task_output->'artifact'->>'checksum'
              AND a.byte_length::text=NEW.task_output->'artifact'->>'byte_length')))
          THEN RAISE EXCEPTION 'fenced publication required' USING ERRCODE='23514'; END IF;
          IF NOT fea.is_queue_worker() AND NOT (
            (OLD.state IN ('queued','retry_wait') AND NEW.state='cancelled') OR
            (OLD.state='running' AND NEW.state='cancel_requested'))
          THEN RAISE EXCEPTION 'worker role required' USING ERRCODE='42501'; END IF;
          IF NOT (OLD.state=NEW.state OR
            (OLD.state='queued' AND NEW.state IN ('running','cancelled','failed')) OR
            (OLD.state='retry_wait' AND NEW.state IN ('queued','cancelled','failed')) OR
            (OLD.state='running' AND NEW.state IN ('cancel_requested','retry_wait','failed','succeeded')) OR
            (OLD.state='cancel_requested' AND NEW.state IN ('cancelled','failed','succeeded')))
          THEN RAISE EXCEPTION 'invalid queue transition' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE OR REPLACE FUNCTION fea.job_artifact_publication_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.job_id IS NOT NULL AND OLD.state='staged' AND NEW.state='published'
            AND (NOT fea.is_queue_worker() OR NOT (
              EXISTS(SELECT 1 FROM fea.result_sets r WHERE r.job_id=NEW.job_id
                AND r.attempt_id=NEW.attempt_id AND NEW.id IN (r.manifest_id,r.fields_id,r.raw_id)) OR
              EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a ON a.id=j.active_attempt_id
                WHERE j.id=NEW.job_id AND j.kind='result_export' AND j.state='running'
                AND a.id=NEW.attempt_id AND a.state='running' AND a.fencing_token=j.fencing_token
                AND a.lease_expires_at>clock_timestamp() AND a.deadline_at>clock_timestamp()
                AND NEW.kind='result_export' AND j.task_output->'artifact'->>'artifact_id'=NEW.id::text
                AND j.task_output->'artifact'->>'checksum'=NEW.checksum
                AND j.task_output->'artifact'->>'byte_length'=NEW.byte_length::text)))
          THEN RAISE EXCEPTION 'job artifact requires fenced publication' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE FUNCTION fea.export_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.kind='result_export' AND NEW.state='published' AND NOT EXISTS(
            SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a ON a.job_id=j.id
            WHERE j.id=NEW.job_id AND j.state='succeeded' AND a.state='succeeded'
            AND a.id=NEW.attempt_id AND a.fencing_token=j.fencing_token
            AND j.task_output->'artifact'->>'artifact_id'=NEW.id::text)
          THEN RAISE EXCEPTION 'export publication incomplete' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE CONSTRAINT TRIGGER export_commit_guard AFTER UPDATE ON fea.artifacts DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.export_commit_guard();

CREATE POLICY export_source_live ON fea.artifacts AS RESTRICTIVE FOR SELECT USING(
          fea.is_queue_worker() OR kind<>'result_export' OR NOT EXISTS(
            SELECT 1 FROM fea.analysis_jobs j JOIN fea.result_tombstones t
              ON t.result_id::text=j.task_payload->>'source_result_id'
            WHERE j.id=artifacts.job_id));

UPDATE fea.alembic_version SET version_num='0012_result_exports' WHERE fea.alembic_version.version_num = '0011_model_proposals';

-- Running upgrade 0012_result_exports -> 0013_spectrum_tasks

ALTER TABLE fea.analysis_jobs ADD COLUMN source_result_id UUID;

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT fk_spectrum_parent
          FOREIGN KEY(tenant_id,project_id,source_result_id)
          REFERENCES fea.result_sets(tenant_id,project_id,id);

ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind;

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK(
          (kind='analysis' AND task_payload IS NULL AND task_output IS NULL
            AND source_result_id IS NULL) OR
          (kind='result_export' AND source_result_id IS NULL AND task_payload IS NOT NULL AND
            jsonb_typeof(task_payload)='object' AND (task_output IS NULL OR
            jsonb_typeof(task_output)='object')) OR
          (kind='response_spectrum' AND source_result_id IS NOT NULL
            AND task_payload IS NOT NULL AND
            jsonb_typeof(task_payload)='object' AND task_output IS NULL AND state<>'succeeded'));

CREATE FUNCTION fea.guard_spectrum_task() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='UPDATE' AND NEW.source_result_id IS DISTINCT FROM OLD.source_result_id
          THEN RAISE EXCEPTION 'immutable spectrum parent' USING ERRCODE='23514'; END IF;
          IF NEW.kind='response_spectrum' AND TG_OP='INSERT' THEN
            PERFORM pg_advisory_xact_lock(hashtextextended(NEW.source_result_id::text,0));
            IF NOT EXISTS(SELECT 1 FROM fea.result_sets r WHERE r.id=NEW.source_result_id
              AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
                IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
              AND r.payload->>'schema_version'='fea-modal-result-set/1'
              AND NEW.task_payload->>'version'='fea-spectrum-task/1'
              AND NEW.task_payload->>'source_result_id'=r.id::text
              AND NEW.task_payload->>'source_manifest_checksum'=
                  r.payload->'manifest_artifact'->>'checksum'
              AND NEW.task_payload->>'source_raw_checksum'=r.payload->'raw_artifact'->>'checksum'
              AND NEW.task_payload->'query'->'modal'->>'input_hash'=
                  r.payload->'header'->'normalization'->'quality'->>'input_hash'
              AND NEW.task_payload->'query'->'modal'->'input'=
                  r.payload->'header'->'mass_evidence'->'input'
              AND NEW.task_payload->'query'->'modal'->>'mass_hash'=
                  r.payload->'header'->'mass_evidence'->>'mass_hash'
              AND NEW.task_payload->'query'->'modal'->>'dependency_hash'=
                  r.payload->'header'->'mass_evidence'->>'dependency_hash'
              AND NEW.task_payload->'query'->'modal'->>'implementation_hash'=
                  r.payload->'header'->'normalization'->>'implementation_hash'
              AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
              AND NEW.wall_ms BETWEEN 1 AND 120000
              AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
              AND NEW.memory_mib BETWEEN 32 AND 2048
              AND NOT EXISTS(SELECT 1 FROM fea.result_tombstones t WHERE t.result_id=r.id))
            THEN RAISE EXCEPTION 'invalid spectrum parent' USING ERRCODE='23514'; END IF;
          END IF;
          RETURN NEW;
        END $$;

CREATE TRIGGER a_spectrum_task_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs FOR EACH ROW EXECUTE FUNCTION fea.guard_spectrum_task();

CREATE FUNCTION fea.retain_spectrum_parent() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          PERFORM pg_advisory_xact_lock(hashtextextended(NEW.result_id::text,0));
          IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.source_result_id=NEW.result_id
              AND j.state IN ('queued','running','retry_wait','cancel_requested'))
          THEN RAISE EXCEPTION 'live spectrum dependency' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE TRIGGER spectrum_parent_retention BEFORE INSERT ON fea.result_tombstones FOR EACH ROW EXECUTE FUNCTION fea.retain_spectrum_parent();

UPDATE fea.alembic_version SET version_num='0013_spectrum_tasks' WHERE fea.alembic_version.version_num = '0012_result_exports';

-- Running upgrade 0013_spectrum_tasks -> 0014_spectrum_publication

ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind;

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK(
          (kind='analysis' AND task_payload IS NULL AND task_output IS NULL
            AND source_result_id IS NULL) OR
          (kind='result_export' AND source_result_id IS NULL AND task_payload IS NOT NULL AND
            jsonb_typeof(task_payload)='object' AND
            (task_output IS NULL OR jsonb_typeof(task_output)='object')) OR
          (kind='response_spectrum' AND source_result_id IS NOT NULL AND task_payload IS NOT NULL
            AND jsonb_typeof(task_payload)='object' AND
            (task_output IS NULL OR ((task_output->>'version')
              IS NOT DISTINCT FROM 'fea-spectrum-output/1')) AND
            (state<>'succeeded' OR task_output IS NOT NULL)));

CREATE FUNCTION fea.spectrum_publication_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.kind='response_spectrum' AND NEW.state='succeeded' AND NOT EXISTS(
            SELECT 1 FROM fea.artifacts x JOIN fea.job_attempts a ON a.id=x.attempt_id
            WHERE x.id::text=NEW.task_output->'artifact'->>'artifact_id'
              AND x.job_id=NEW.id AND x.tenant_id=NEW.tenant_id AND x.project_id=NEW.project_id
              AND x.kind='result_manifest' AND x.format='json' AND x.state='published'
              AND x.checksum=NEW.task_output->'artifact'->>'checksum'
              AND x.byte_length::text=NEW.task_output->'artifact'->>'byte_length'
              AND a.id=OLD.active_attempt_id AND a.fencing_token=OLD.fencing_token
              AND a.state IN ('running','succeeded') AND a.lease_expires_at>clock_timestamp()
              AND a.deadline_at>clock_timestamp())
          THEN RAISE EXCEPTION 'fenced spectrum publication required' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE TRIGGER spectrum_publication_guard BEFORE UPDATE ON fea.analysis_jobs FOR EACH ROW EXECUTE FUNCTION fea.spectrum_publication_guard();

CREATE OR REPLACE FUNCTION fea.job_artifact_publication_guard()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.job_id IS NOT NULL AND OLD.state='staged' AND NEW.state='published'
            AND (NOT fea.is_queue_worker() OR NOT (
              EXISTS(SELECT 1 FROM fea.result_sets r WHERE r.job_id=NEW.job_id
                AND r.attempt_id=NEW.attempt_id
                AND NEW.id IN (r.manifest_id,r.fields_id,r.raw_id)) OR
              EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a
                ON a.id=j.active_attempt_id WHERE j.id=NEW.job_id AND j.state='running'
                AND a.id=NEW.attempt_id AND a.state='running' AND a.fencing_token=j.fencing_token
                AND a.lease_expires_at>clock_timestamp() AND a.deadline_at>clock_timestamp()
                AND ((j.kind='result_export' AND NEW.kind='result_export') OR
                     (j.kind='response_spectrum' AND NEW.kind='result_manifest'
                      AND NEW.format='json'))
                AND j.task_output->'artifact'->>'artifact_id'=NEW.id::text
                AND j.task_output->'artifact'->>'checksum'=NEW.checksum
                AND j.task_output->'artifact'->>'byte_length'=NEW.byte_length::text)))
          THEN RAISE EXCEPTION 'job artifact requires fenced publication'
            USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE FUNCTION fea.spectrum_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.job_id
              AND j.kind='response_spectrum') AND NEW.state='published' AND NOT EXISTS(
            SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a ON a.job_id=j.id
            WHERE j.id=NEW.job_id AND j.state='succeeded' AND a.state='succeeded'
              AND a.id=NEW.attempt_id AND a.fencing_token=j.fencing_token
              AND a.lease_expires_at>clock_timestamp() AND a.deadline_at>clock_timestamp()
              AND j.task_output->'artifact'->>'artifact_id'=NEW.id::text)
          THEN RAISE EXCEPTION 'incomplete spectrum commit' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE CONSTRAINT TRIGGER spectrum_commit_guard AFTER UPDATE ON fea.artifacts DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.spectrum_commit_guard();

CREATE FUNCTION fea.spectrum_output_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.kind='response_spectrum' AND NEW.task_output IS NOT NULL AND NOT EXISTS(
            SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.id AND j.state='succeeded'
              AND j.task_output=NEW.task_output)
          THEN RAISE EXCEPTION 'partial spectrum output commit' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE CONSTRAINT TRIGGER spectrum_output_commit_guard AFTER UPDATE ON fea.analysis_jobs DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.spectrum_output_commit_guard();

CREATE POLICY spectrum_source_live ON fea.artifacts AS RESTRICTIVE FOR SELECT USING(
          fea.is_queue_worker() OR NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j
            JOIN fea.result_tombstones t ON t.result_id=j.source_result_id
            WHERE j.id=artifacts.job_id AND j.kind='response_spectrum'));

UPDATE fea.alembic_version SET version_num='0014_spectrum_publication' WHERE fea.alembic_version.version_num = '0013_spectrum_tasks';

-- Running upgrade 0014_spectrum_publication -> 0015_spectrum_exports

ALTER TABLE fea.analysis_jobs ADD COLUMN source_job_id UUID;

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT fk_spectrum_export_source
          FOREIGN KEY(tenant_id,project_id,source_job_id)
          REFERENCES fea.analysis_jobs(tenant_id,project_id,id);

ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind;

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK(
          (kind='analysis' AND task_payload IS NULL AND task_output IS NULL
            AND source_result_id IS NULL AND source_job_id IS NULL) OR
          (kind='result_export' AND source_result_id IS NULL AND source_job_id IS NULL
            AND task_payload IS NOT NULL AND jsonb_typeof(task_payload)='object'
            AND (task_output IS NULL OR jsonb_typeof(task_output)='object')) OR
          (kind='response_spectrum' AND source_result_id IS NOT NULL AND source_job_id IS NULL
            AND task_payload IS NOT NULL AND jsonb_typeof(task_payload)='object'
            AND (task_output IS NULL OR task_output->>'version'='fea-spectrum-output/1')
            AND (state<>'succeeded' OR task_output IS NOT NULL)) OR
          (kind='spectrum_export' AND source_result_id IS NOT NULL AND source_job_id IS NOT NULL
            AND task_payload IS NOT NULL AND jsonb_typeof(task_payload)='object'
            AND task_payload->>'version'='fea-spectrum-export-task/1'
            AND (task_output IS NULL OR task_output->>'version'='fea-spectrum-export-output/1')
            AND (state<>'succeeded' OR task_output IS NOT NULL)));

CREATE FUNCTION fea.guard_spectrum_export() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='UPDATE' AND NEW.source_job_id IS DISTINCT FROM OLD.source_job_id
          THEN RAISE EXCEPTION 'immutable spectrum export source' USING ERRCODE='23514'; END IF;
          IF NEW.kind='spectrum_export' AND TG_OP='INSERT' THEN
            PERFORM pg_advisory_xact_lock(hashtextextended(NEW.source_result_id::text,0));
            IF NOT EXISTS(SELECT 1 FROM fea.analysis_jobs s
              JOIN fea.result_sets r ON r.id=NEW.source_result_id
              JOIN fea.artifacts a ON a.id::text=s.task_output->'artifact'->>'artifact_id'
              WHERE s.id=NEW.source_job_id AND s.kind='response_spectrum' AND s.state='succeeded'
                AND s.source_result_id=r.id
                AND ROW(s.tenant_id,s.project_id,s.revision_id,s.plan_id,s.plan_hash)
                  IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,
                    NEW.plan_id,NEW.plan_hash)
                AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
                  IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
                AND NEW.task_payload->>'source_job_id'=s.id::text
                AND NEW.task_payload->>'source_result_id'=r.id::text
                AND NEW.task_payload->>'source_manifest_checksum'=
                  r.payload->'manifest_artifact'->>'checksum'
                AND NEW.task_payload->'source'->'source'->'source'=s.task_payload
                AND NEW.task_payload->'source'->'source'->'output'=s.task_output
                AND NEW.task_payload->'source'->'source'->'job'->>'job_id'=s.id::text
                AND NEW.task_payload->'source'->'source'->'job'->>'project_id'=s.project_id::text
                AND NEW.task_payload->'source'->'source'->'job'->>'revision_id'=s.revision_id::text
                AND NEW.task_payload->'source'->'source'->'job'->>'plan_id'=s.plan_id::text
                AND NEW.task_payload->'source'->'source'->'job'->>'plan_hash'=s.plan_hash
                AND NEW.task_payload->'source'->'source'->'job'->>'state'='succeeded'
                AND NEW.task_payload->'request'->>'format'='csv'
                AND NEW.task_payload->'request'->>'expected_receipt_checksum'=a.checksum
                AND a.state='published' AND a.kind='result_manifest' AND a.format='json'
                AND a.job_id=s.id AND a.tenant_id=s.tenant_id AND a.project_id=s.project_id
                AND a.checksum=s.task_output->'artifact'->>'checksum'
                AND a.byte_length::text=s.task_output->'artifact'->>'byte_length'
                AND NEW.wall_ms=30000 AND NEW.memory_mib=256 AND NEW.max_attempts=1
                AND NOT EXISTS(SELECT 1 FROM fea.result_tombstones t WHERE t.result_id=r.id))
            THEN RAISE EXCEPTION 'invalid spectrum export source' USING ERRCODE='23514'; END IF;
          END IF;
          IF NEW.kind='spectrum_export' AND NEW.state='succeeded' THEN
            IF NOT fea.is_queue_worker() OR NOT EXISTS(
              SELECT 1 FROM fea.artifacts x JOIN fea.job_attempts a ON a.id=x.attempt_id
              WHERE x.id::text=NEW.task_output->'artifact'->>'artifact_id'
                AND x.job_id=NEW.id AND x.tenant_id=NEW.tenant_id AND x.project_id=NEW.project_id
                AND x.kind='result_export' AND x.format='csv' AND x.state='published'
                AND x.checksum=NEW.task_output->'artifact'->>'checksum'
                AND x.byte_length::text=NEW.task_output->'artifact'->>'byte_length'
                AND NEW.task_output->'conversion'->>'checksum'=x.checksum
                AND NEW.task_output->'conversion'->>'byte_length'=x.byte_length::text
                AND NEW.task_output->'conversion'->>'export_job_id'=NEW.id::text
                AND NEW.task_output->'conversion'->>'export_attempt_id'=a.id::text
                AND NEW.task_output->'conversion'->>'source_receipt_checksum'=
                  NEW.task_payload->'request'->>'expected_receipt_checksum'
                AND a.job_id=NEW.id AND a.id=OLD.active_attempt_id
                AND a.fencing_token=OLD.fencing_token AND a.state IN ('running','succeeded')
                AND a.lease_expires_at>clock_timestamp() AND a.deadline_at>clock_timestamp())
            THEN RAISE EXCEPTION 'fenced spectrum export required' USING ERRCODE='23514'; END IF;
          END IF;
          RETURN NEW;
        END $$;

CREATE TRIGGER a_spectrum_export_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs FOR EACH ROW EXECUTE FUNCTION fea.guard_spectrum_export();

CREATE OR REPLACE FUNCTION fea.job_artifact_publication_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.job_id IS NOT NULL AND OLD.state='staged' AND NEW.state='published'
            AND (NOT fea.is_queue_worker() OR NOT (
              EXISTS(SELECT 1 FROM fea.result_sets r WHERE r.job_id=NEW.job_id
                AND r.attempt_id=NEW.attempt_id
                AND NEW.id IN (r.manifest_id,r.fields_id,r.raw_id)) OR
              EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a
                ON a.id=j.active_attempt_id WHERE j.id=NEW.job_id AND j.state='running'
                AND a.id=NEW.attempt_id AND a.state='running' AND a.fencing_token=j.fencing_token
                AND a.lease_expires_at>clock_timestamp() AND a.deadline_at>clock_timestamp()
                AND ((j.kind='result_export' AND NEW.kind='result_export') OR
                     (j.kind='response_spectrum' AND NEW.kind='result_manifest'
                       AND NEW.format='json') OR
                     (j.kind='spectrum_export' AND NEW.kind='result_export' AND NEW.format='csv'))
                AND j.task_output->'artifact'->>'artifact_id'=NEW.id::text
                AND j.task_output->'artifact'->>'checksum'=NEW.checksum
                AND j.task_output->'artifact'->>'byte_length'=NEW.byte_length::text)))
          THEN RAISE EXCEPTION 'job artifact requires fenced publication'
            USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE FUNCTION fea.spectrum_export_output_commit_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.kind='spectrum_export' AND NEW.task_output IS NOT NULL AND NOT EXISTS(
            SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.id AND j.state='succeeded'
              AND j.task_output=NEW.task_output)
          THEN RAISE EXCEPTION 'partial spectrum export commit' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE CONSTRAINT TRIGGER spectrum_export_output_commit_guard AFTER UPDATE ON fea.analysis_jobs DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.spectrum_export_output_commit_guard();

UPDATE fea.alembic_version SET version_num='0015_spectrum_exports' WHERE fea.alembic_version.version_num = '0014_spectrum_publication';

-- Running upgrade 0015_spectrum_exports -> 0016_spectrum_waiting

ALTER TABLE fea.analysis_jobs ADD COLUMN dependency_payload JSONB;

CREATE FUNCTION fea.spectrum_bind_allowed(before_row fea.analysis_jobs,
 after_row fea.analysis_jobs) RETURNS boolean LANGUAGE sql AS $$
 SELECT coalesce(fea.is_queue_worker() AND before_row.kind='response_spectrum'
   AND after_row.kind=before_row.kind AND before_row.dependency_payload IS NOT NULL
   AND after_row.dependency_payload=before_row.dependency_payload
   AND before_row.task_payload IS NULL AND after_row.task_payload IS NOT NULL
   AND before_row.source_result_id IS NULL AND after_row.source_result_id IS NOT NULL
   AND before_row.state='running' AND after_row.state='running'
   AND after_row.active_attempt_id=before_row.active_attempt_id
   AND after_row.fencing_token=before_row.fencing_token
   AND after_row.source_job_id=before_row.source_job_id
   AND after_row.task_payload->'query'=before_row.dependency_payload->'query'
   AND after_row.task_payload->'wall_time_seconds'=
       before_row.dependency_payload->'wall_time_seconds'
   AND after_row.task_payload->'memory_mib'=before_row.dependency_payload->'memory_mib'
   AND EXISTS(SELECT 1 FROM fea.job_attempts a WHERE a.id=before_row.active_attempt_id
     AND a.job_id=before_row.id AND a.state='running'
     AND a.fencing_token=before_row.fencing_token AND a.lease_expires_at>clock_timestamp()
     AND a.deadline_at>clock_timestamp()),false) $$;

ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind;

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK(
 (kind='analysis' AND task_payload IS NULL AND task_output IS NULL
   AND source_result_id IS NULL AND source_job_id IS NULL AND dependency_payload IS NULL) OR
 (kind='result_export' AND source_result_id IS NULL AND source_job_id IS NULL
   AND dependency_payload IS NULL AND jsonb_typeof(task_payload)='object'
   AND task_payload IS NOT NULL AND (task_output IS NULL OR jsonb_typeof(task_output)='object')) OR
 (kind='spectrum_export' AND source_result_id IS NOT NULL AND source_job_id IS NOT NULL
   AND dependency_payload IS NULL AND task_payload IS NOT NULL
   AND task_payload->>'version'='fea-spectrum-export-task/1'
   AND (task_output IS NULL OR task_output->>'version'='fea-spectrum-export-output/1')
   AND (state<>'succeeded' OR task_output IS NOT NULL)) OR
 (kind='response_spectrum'
   AND ((dependency_payload IS NULL AND source_job_id IS NULL AND source_result_id IS NOT NULL
     AND task_payload IS NOT NULL)
    OR (dependency_payload IS NOT NULL AND source_job_id IS NOT NULL
     AND dependency_payload->>'version'='fea-spectrum-dependency/1'
     AND ((task_payload IS NULL AND source_result_id IS NULL AND task_output IS NULL
       AND state<>'succeeded') OR (task_payload IS NOT NULL AND source_result_id IS NOT NULL))))
   AND (task_payload IS NULL OR task_payload->>'version'='fea-spectrum-task/1')
   AND (task_output IS NULL OR (task_output->>'version')
        IS NOT DISTINCT FROM 'fea-spectrum-output/1')
   AND (state<>'succeeded' OR task_output IS NOT NULL)));

CREATE FUNCTION fea.guard_spectrum_dependency() RETURNS trigger
        LANGUAGE plpgsql AS $$
 BEGIN
  IF TG_OP='UPDATE' AND NEW.dependency_payload IS DISTINCT FROM OLD.dependency_payload
  THEN RAISE EXCEPTION 'immutable deferred spectrum' USING ERRCODE='23514'; END IF;
  IF TG_OP='INSERT' AND NEW.dependency_payload IS NOT NULL THEN
   PERFORM pg_advisory_xact_lock(hashtextextended(NEW.source_job_id::text,0));
   IF NEW.kind<>'response_spectrum' OR NEW.task_payload IS NOT NULL
    OR NEW.source_result_id IS NOT NULL OR NEW.state<>'queued' OR NOT EXISTS(
     SELECT 1 FROM fea.analysis_jobs p JOIN fea.analysis_plans l ON l.id=p.plan_id
     WHERE p.id=NEW.source_job_id AND p.kind='analysis'
      AND ROW(p.tenant_id,p.project_id,p.revision_id,p.plan_id,p.plan_hash)
        IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,
          NEW.revision_id,NEW.plan_id,NEW.plan_hash)
      AND p.state IN ('queued','running','retry_wait','succeeded')
      AND l.payload->'request'->>'kind'='modal'
      AND NEW.dependency_payload->>'source_job_id'=p.id::text
      AND NEW.dependency_payload->>'source_plan_hash'=p.plan_hash
      AND NEW.dependency_payload->'query'->'modal'->>'revision_id'=p.revision_id::text
      AND NEW.dependency_payload->'query'->'modal'->'input'=
        l.payload->'execution'->'modal'->'analysis'
      AND NEW.dependency_payload->'query'->'modal'->>'mass_hash'=
        l.payload->'execution'->'modal'->>'mass_hash'
      AND NEW.dependency_payload->'query'->'modal'->>'dependency_hash'=
        l.payload->'execution'->'modal'->>'modal_dependency_hash'
      AND NEW.dependency_payload->'query'->'modal'->>'compiled_hash'=
        l.payload->'execution'->'modal'->>'compiled_hash'
      AND NEW.dependency_payload->'query'->'modal'->>'implementation_hash'=
        l.payload->'execution'->'modal'->>'runtime_source_hash'
      AND NEW.wall_ms=ceil((NEW.dependency_payload->>'wall_time_seconds')::numeric*1000)
      AND NEW.wall_ms BETWEEN 1 AND 120000
      AND NEW.memory_mib=(NEW.dependency_payload->>'memory_mib')::int
      AND NEW.memory_mib BETWEEN 32 AND 2048 AND NEW.max_attempts=1)
   THEN RAISE EXCEPTION 'invalid deferred modal parent' USING ERRCODE='23514'; END IF;
  END IF;
  RETURN NEW;
 END $$;

CREATE TRIGGER a_spectrum_dependency_guard BEFORE INSERT OR UPDATE
         ON fea.analysis_jobs FOR EACH ROW EXECUTE FUNCTION fea.guard_spectrum_dependency();

CREATE OR REPLACE FUNCTION fea.guard_export_task() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='UPDATE' THEN
            IF NEW.kind IS DISTINCT FROM OLD.kind
              OR (NEW.task_payload IS DISTINCT FROM OLD.task_payload
                AND NOT fea.spectrum_bind_allowed(OLD,NEW))
              OR (NEW.task_output IS DISTINCT FROM OLD.task_output AND
                (OLD.task_output IS NOT NULL OR NOT fea.is_queue_worker() OR OLD.state<>'running'))
            THEN RAISE EXCEPTION 'immutable export task' USING ERRCODE='23514'; END IF;
          END IF;
          IF NEW.kind='result_export' AND NOT EXISTS(
            SELECT 1 FROM fea.result_sets r WHERE r.id::text=NEW.task_payload->>'source_result_id'
            AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
              IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
            AND r.payload->'manifest_artifact'->>'checksum'=
              NEW.task_payload->>'source_manifest_checksum')
          THEN RAISE EXCEPTION 'export source differs' USING ERRCODE='23514'; END IF;
          RETURN NEW;
        END $$;

CREATE OR REPLACE FUNCTION fea.guard_spectrum_task() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='UPDATE' AND NEW.source_result_id IS DISTINCT FROM OLD.source_result_id
            AND NOT fea.spectrum_bind_allowed(OLD,NEW)
          THEN RAISE EXCEPTION 'immutable spectrum parent' USING ERRCODE='23514'; END IF;
          IF NEW.kind='response_spectrum' AND NEW.task_payload IS NOT NULL
            AND (TG_OP='INSERT' OR NEW.task_payload IS DISTINCT FROM OLD.task_payload) THEN
            PERFORM pg_advisory_xact_lock(hashtextextended(NEW.source_result_id::text,0));
            IF NOT EXISTS(SELECT 1 FROM fea.result_sets r WHERE r.id=NEW.source_result_id
              AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
                IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
              AND r.payload->>'schema_version'='fea-modal-result-set/1'
              AND (NEW.dependency_payload IS NULL OR r.job_id=NEW.source_job_id)
              AND NEW.task_payload->>'version'='fea-spectrum-task/1'
              AND NEW.task_payload->>'source_result_id'=r.id::text
              AND NEW.task_payload->>'source_manifest_checksum'=
                  r.payload->'manifest_artifact'->>'checksum'
              AND NEW.task_payload->>'source_raw_checksum'=r.payload->'raw_artifact'->>'checksum'
              AND NEW.task_payload->'query'->'modal'->>'input_hash'=
                  r.payload->'header'->'normalization'->'quality'->>'input_hash'
              AND NEW.task_payload->'query'->'modal'->'input'=
                  r.payload->'header'->'mass_evidence'->'input'
              AND NEW.task_payload->'query'->'modal'->>'mass_hash'=
                  r.payload->'header'->'mass_evidence'->>'mass_hash'
              AND NEW.task_payload->'query'->'modal'->>'dependency_hash'=
                  r.payload->'header'->'mass_evidence'->>'dependency_hash'
              AND NEW.task_payload->'query'->'modal'->>'implementation_hash'=
                  r.payload->'header'->'normalization'->>'implementation_hash'
              AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
              AND NEW.wall_ms BETWEEN 1 AND 120000
              AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
              AND NEW.memory_mib BETWEEN 32 AND 2048
              AND NOT EXISTS(SELECT 1 FROM fea.result_tombstones t WHERE t.result_id=r.id))
            THEN RAISE EXCEPTION 'invalid spectrum parent' USING ERRCODE='23514'; END IF;
          END IF;
          RETURN NEW;
        END $$;

CREATE OR REPLACE FUNCTION fea.retain_spectrum_parent() RETURNS trigger
        LANGUAGE plpgsql AS $$
 DECLARE parent_job uuid;
 BEGIN
  SELECT job_id INTO parent_job FROM fea.result_sets WHERE id=NEW.result_id;
  PERFORM pg_advisory_xact_lock(hashtextextended(parent_job::text,0));
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.result_id::text,0));
  IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE
   (j.source_result_id=NEW.result_id OR
    (j.dependency_payload IS NOT NULL AND j.source_job_id=parent_job))
    AND j.state IN ('queued','running','retry_wait','cancel_requested'))
  THEN RAISE EXCEPTION 'live spectrum dependency' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END $$;

UPDATE fea.alembic_version SET version_num='0016_spectrum_waiting' WHERE fea.alembic_version.version_num = '0015_spectrum_exports';

-- Running upgrade 0016_spectrum_waiting -> 0017_modal_history

DO $$ DECLARE previous text; BEGIN
      SELECT pg_get_expr(conbin,conrelid) INTO STRICT previous FROM pg_constraint
       WHERE conrelid='fea.analysis_jobs'::regclass AND conname='ck_jobs_kind';
      ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind;
      EXECUTE 'ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK (('
        || previous || ') OR (kind=''modal_history'' AND source_result_id IS NOT NULL
        AND source_job_id IS NULL AND dependency_payload IS NULL AND task_payload IS NOT NULL
        AND (task_payload->>''version'') IS NOT DISTINCT FROM ''fea-history-task/1''
        AND (task_output IS NULL OR (task_output->>''version'') IS NOT DISTINCT FROM ''fea-history-output/1'')
        AND (state<>''succeeded'' OR task_output IS NOT NULL)))';
    END $$;

CREATE FUNCTION fea.guard_history_task() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.kind='modal_history' AND TG_OP='INSERT' THEN
        PERFORM pg_advisory_xact_lock(hashtextextended(NEW.source_result_id::text,0));
        IF NOT EXISTS(SELECT 1 FROM fea.result_sets r
          WHERE r.id=NEW.source_result_id
          AND ROW(r.tenant_id,r.project_id,r.revision_id,r.plan_id)
           IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id)
          AND r.payload->>'schema_version'='fea-modal-result-set/1'
          AND NEW.task_payload->>'source_result_id'=r.id::text
          AND NEW.task_payload->>'source_manifest_checksum'=r.payload->'manifest_artifact'->>'checksum'
          AND NEW.task_payload->>'source_raw_checksum'=r.payload->'raw_artifact'->>'checksum'
          AND NEW.task_payload->'query'->'modal'->>'input_hash'=
            r.payload->'header'->'normalization'->'quality'->>'input_hash'
          AND NEW.task_payload->'query'->'modal'->'input'=
            r.payload->'header'->'mass_evidence'->'input'
          AND NEW.task_payload->'query'->'settings'->'mass'=
            NEW.task_payload->'query'->'modal'->'input'->'mass'
          AND NEW.task_payload->'query'->'settings'->'modal'=
            NEW.task_payload->'query'->'modal'->'input'->'settings'
          AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
          AND NEW.wall_ms BETWEEN 1 AND 120000
          AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
          AND NEW.memory_mib BETWEEN 32 AND 2048 AND NEW.max_attempts=1
          AND NOT EXISTS(SELECT 1 FROM fea.result_tombstones t WHERE t.result_id=r.id))
        THEN RAISE EXCEPTION 'invalid modal history parent' USING ERRCODE='23514'; END IF;
      END IF;
      RETURN NEW;
    END $$;

CREATE TRIGGER a_history_task_guard BEFORE INSERT OR UPDATE
      ON fea.analysis_jobs FOR EACH ROW EXECUTE FUNCTION fea.guard_history_task();

DO $$ DECLARE definition text; original text; BEGIN
      SELECT pg_get_functiondef('fea.job_artifact_publication_guard()'::regprocedure) INTO original;
      definition := replace(original, 'j.kind=''response_spectrum''',
        'j.kind IN (''response_spectrum'',''modal_history'')');
      IF definition=original THEN RAISE EXCEPTION 'publication guard shape differs'; END IF;
      EXECUTE definition;
    END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.spectrum_publication_guard()'::regprocedure) INTO definition;
          definition := replace(replace(definition, 'fea.spectrum_publication_guard', 'fea.history_publication_guard'),
            '''response_spectrum''', '''modal_history''');
          EXECUTE definition;
        END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.spectrum_commit_guard()'::regprocedure) INTO definition;
          definition := replace(replace(definition, 'fea.spectrum_commit_guard', 'fea.history_commit_guard'),
            '''response_spectrum''', '''modal_history''');
          EXECUTE definition;
        END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.spectrum_output_commit_guard()'::regprocedure) INTO definition;
          definition := replace(replace(definition, 'fea.spectrum_output_commit_guard', 'fea.history_output_commit_guard'),
            '''response_spectrum''', '''modal_history''');
          EXECUTE definition;
        END $$;

CREATE TRIGGER history_publication_guard BEFORE UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.history_publication_guard();

CREATE CONSTRAINT TRIGGER history_commit_guard AFTER UPDATE ON fea.artifacts
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.history_commit_guard();

CREATE CONSTRAINT TRIGGER history_output_commit_guard AFTER UPDATE ON fea.analysis_jobs
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.history_output_commit_guard();

CREATE POLICY history_source_live ON fea.artifacts AS RESTRICTIVE FOR SELECT USING(
      fea.is_queue_worker() OR NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j
        JOIN fea.result_tombstones t ON t.result_id=j.source_result_id
        WHERE j.id=artifacts.job_id AND j.kind='modal_history'));

UPDATE fea.alembic_version SET version_num='0017_modal_history' WHERE fea.alembic_version.version_num = '0016_spectrum_waiting';

-- Running upgrade 0017_modal_history -> 0018_pdelta_tasks

DO $$ DECLARE previous text; BEGIN
      SELECT pg_get_expr(conbin,conrelid) INTO STRICT previous FROM pg_constraint
       WHERE conrelid='fea.analysis_jobs'::regclass AND conname='ck_jobs_kind';
      ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind;
      EXECUTE 'ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK (('
        || previous || ') OR (kind=''p_delta'' AND source_result_id IS NULL
        AND source_job_id IS NULL AND dependency_payload IS NULL AND task_payload IS NOT NULL
        AND (task_payload->>''version'') IS NOT DISTINCT FROM ''fea-pdelta-task/1''
        AND (task_output IS NULL OR (task_output->>''version'') IS NOT DISTINCT FROM ''fea-pdelta-output/1'')
        AND (state<>''succeeded'' OR task_output IS NOT NULL)))';
    END $$;

CREATE FUNCTION fea.guard_pdelta_task() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.kind='p_delta' AND TG_OP='INSERT' AND NOT EXISTS(
        SELECT 1 FROM fea.analysis_plans p WHERE p.id=NEW.plan_id
        AND ROW(p.tenant_id,p.project_id,p.revision_id,p.plan_hash)
          IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_hash)
        AND p.payload->'request'->>'kind'='linear_static'
        AND p.payload->'solver'->>'engine' LIKE 'native-%%'
        AND p.payload->'execution'->'settings'->'compiler'->>'constraint_policy'='spatial_rigid_3d'
        AND NEW.task_payload->>'source_plan_id'=p.id::text
        AND NEW.task_payload->>'source_plan_hash'=p.plan_hash
        AND NEW.task_payload->>'revision_id'=p.revision_id::text
        AND NEW.task_payload->>'compiled_hash'=p.payload->'execution'->>'compiled_hash'
        AND NEW.task_payload->'settings'->'case_ids' <@ p.payload->'request'->'case_ids'
        AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
        AND NEW.wall_ms BETWEEN 1 AND 120000
        AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
        AND NEW.memory_mib BETWEEN 32 AND 2048 AND NEW.max_attempts=1)
      THEN RAISE EXCEPTION 'invalid P-Delta input plan' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

CREATE TRIGGER a_pdelta_task_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.guard_pdelta_task();

DO $$ DECLARE definition text; original text; BEGIN
      SELECT pg_get_functiondef('fea.job_artifact_publication_guard()'::regprocedure) INTO original;
      definition := replace(original, 'j.kind IN (''response_spectrum'',''modal_history'')',
        'j.kind IN (''response_spectrum'',''modal_history'',''p_delta'')');
      IF definition=original THEN RAISE EXCEPTION 'publication guard shape differs'; END IF;
      EXECUTE definition;
    END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.history_publication_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.history_publication_guard', 'fea.pdelta_publication_guard'),
            '''modal_history''', '''p_delta''');
        END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.history_commit_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.history_commit_guard', 'fea.pdelta_commit_guard'),
            '''modal_history''', '''p_delta''');
        END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.history_output_commit_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.history_output_commit_guard', 'fea.pdelta_output_commit_guard'),
            '''modal_history''', '''p_delta''');
        END $$;

CREATE TRIGGER pdelta_publication_guard BEFORE UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.pdelta_publication_guard();

CREATE CONSTRAINT TRIGGER pdelta_commit_guard AFTER UPDATE ON fea.artifacts
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.pdelta_commit_guard();

CREATE CONSTRAINT TRIGGER pdelta_output_commit_guard AFTER UPDATE ON fea.analysis_jobs
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.pdelta_output_commit_guard();

UPDATE fea.alembic_version SET version_num='0018_pdelta_tasks' WHERE fea.alembic_version.version_num = '0017_modal_history';

-- Running upgrade 0018_pdelta_tasks -> 0019_unilateral_tasks

DO $$ DECLARE previous text; BEGIN
      SELECT pg_get_expr(conbin,conrelid) INTO STRICT previous FROM pg_constraint
       WHERE conrelid='fea.analysis_jobs'::regclass AND conname='ck_jobs_kind';
      ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind;
      EXECUTE 'ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK (('
        || previous || ') OR (kind=''unilateral_axial'' AND source_result_id IS NULL
        AND source_job_id IS NULL AND dependency_payload IS NULL AND task_payload IS NOT NULL
        AND (task_payload->>''version'') IS NOT DISTINCT FROM ''fea-axial-task/1''
        AND (task_output IS NULL OR (task_output->>''version'') IS NOT DISTINCT FROM ''fea-axial-output/1'')
        AND (state<>''succeeded'' OR task_output IS NOT NULL)))';
    END $$;

CREATE FUNCTION fea.guard_axial_task() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.kind='unilateral_axial' AND TG_OP='INSERT' AND NOT EXISTS(
        SELECT 1 FROM fea.analysis_plans p WHERE p.id=NEW.plan_id
        AND ROW(p.tenant_id,p.project_id,p.revision_id,p.plan_hash)
          IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_hash)
        AND p.payload->'request'->>'kind'='linear_static'
        AND p.payload->'solver'->>'engine' LIKE 'native-%%'
        AND coalesce(p.payload->'execution'->'settings'->'compiler'->>'constraint_policy','reject') IN ('reject','spatial_rigid_3d')
        AND coalesce(p.payload->'execution'->'mesh','null'::jsonb)='null'::jsonb
        AND NEW.task_payload->'settings'->>'idealization'='axial_only_from_eb_geometry/1'
        AND NEW.task_payload->'settings'->>'member_load_policy'='reject_member_loads_and_active_self_weight'
        AND NEW.task_payload->'settings'->>'mass_policy'='not_used_in_static_axial_analysis'
        AND NEW.task_payload->'settings'->>'geometric_policy'='fixed_geometry_no_pdelta'
        AND NEW.task_payload->>'source_plan_id'=p.id::text
        AND NEW.task_payload->>'source_plan_hash'=p.plan_hash
        AND NEW.task_payload->>'revision_id'=p.revision_id::text
        AND NEW.task_payload->>'compiled_hash'=p.payload->'execution'->>'compiled_hash'
        AND NEW.task_payload->'settings'->'case_ids' <@ p.payload->'request'->'case_ids'
        AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
        AND NEW.wall_ms BETWEEN 1 AND 120000
        AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
        AND NEW.memory_mib BETWEEN 32 AND 2048 AND NEW.max_attempts=1)
      THEN RAISE EXCEPTION 'invalid axial-only input plan' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

CREATE TRIGGER a_axial_task_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.guard_axial_task();

DO $$ DECLARE definition text; original text; BEGIN
      SELECT pg_get_functiondef('fea.job_artifact_publication_guard()'::regprocedure) INTO original;
      definition := replace(original, 'j.kind IN (''response_spectrum'',''modal_history'',''p_delta'')',
        'j.kind IN (''response_spectrum'',''modal_history'',''p_delta'',''unilateral_axial'')');
      IF definition=original THEN RAISE EXCEPTION 'publication guard shape differs'; END IF;
      EXECUTE definition;
    END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.pdelta_publication_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.pdelta_publication_guard', 'fea.axial_publication_guard'),
            '''p_delta''', '''unilateral_axial''');
        END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.pdelta_commit_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.pdelta_commit_guard', 'fea.axial_commit_guard'),
            '''p_delta''', '''unilateral_axial''');
        END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.pdelta_output_commit_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.pdelta_output_commit_guard', 'fea.axial_output_commit_guard'),
            '''p_delta''', '''unilateral_axial''');
        END $$;

CREATE TRIGGER axial_publication_guard BEFORE UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.axial_publication_guard();

CREATE CONSTRAINT TRIGGER axial_commit_guard AFTER UPDATE ON fea.artifacts
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.axial_commit_guard();

CREATE CONSTRAINT TRIGGER axial_output_commit_guard AFTER UPDATE ON fea.analysis_jobs
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.axial_output_commit_guard();

UPDATE fea.alembic_version SET version_num='0019_unilateral_tasks' WHERE fea.alembic_version.version_num = '0018_pdelta_tasks';

-- Running upgrade 0019_unilateral_tasks -> 0020_material_static

DO $$ DECLARE previous text; BEGIN
      SELECT pg_get_expr(conbin,conrelid) INTO STRICT previous FROM pg_constraint
       WHERE conrelid='fea.analysis_jobs'::regclass AND conname='ck_jobs_kind';
      ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind;
      EXECUTE 'ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK (('
        || previous || ') OR (kind=''material_static'' AND source_result_id IS NULL
        AND source_job_id IS NULL AND dependency_payload IS NULL AND task_payload IS NOT NULL
        AND (task_payload->>''version'') IS NOT DISTINCT FROM ''fea-material-static-task/1''
        AND (task_output IS NULL OR (task_output->>''version'') IS NOT DISTINCT FROM ''fea-material-static-output/1'')
        AND (state<>''succeeded'' OR task_output IS NOT NULL)))';
    END $$;

CREATE FUNCTION fea.guard_material_static_task() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.kind='material_static' AND TG_OP='INSERT' AND NOT EXISTS(
        SELECT 1 FROM fea.analysis_plans p WHERE p.id=NEW.plan_id
        AND ROW(p.tenant_id,p.project_id,p.revision_id,p.plan_hash)
          IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_hash)
        AND p.payload->'request'->>'kind'='linear_static'
        AND p.payload->'solver'->>'engine' LIKE 'native-%%'
        AND p.payload->'execution'->'settings'->'compiler'->>'constraint_policy'='spatial_rigid_3d'
        AND coalesce(p.payload->'execution'->'mesh','null'::jsonb)='null'::jsonb
        AND NEW.task_payload->'definition'->>'material_policy'='fixed_geometry_bilinear_hinges'
        AND coalesce(NEW.task_payload->'definition'->'settings'->'constitutive'->'shells','[]'::jsonb)='[]'::jsonb
        AND NEW.task_payload->>'source_plan_id'=p.id::text
        AND NEW.task_payload->>'source_plan_hash'=p.plan_hash
        AND NEW.task_payload->>'revision_id'=p.revision_id::text
        AND NEW.task_payload->>'compiled_hash'=p.payload->'execution'->>'compiled_hash'
        AND p.payload->'request'->'case_ids' ? (NEW.task_payload->'definition'->'settings'->>'case_id')
        AND (NEW.task_payload->'definition'->'settings'->>'preload_case_id' IS NULL
          OR p.payload->'request'->'case_ids' ? (NEW.task_payload->'definition'->'settings'->>'preload_case_id'))
        AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
        AND NEW.wall_ms BETWEEN 1 AND 120000
        AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
        AND NEW.memory_mib BETWEEN 32 AND 2048 AND NEW.max_attempts=1)
      THEN RAISE EXCEPTION 'invalid material-static input plan' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

CREATE TRIGGER a_material_static_task_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.guard_material_static_task();

DO $$ DECLARE definition text; original text; BEGIN
      SELECT pg_get_functiondef('fea.job_artifact_publication_guard()'::regprocedure) INTO original;
      definition := replace(original, 'j.kind IN (''response_spectrum'',''modal_history'',''p_delta'',''unilateral_axial'')',
        'j.kind IN (''response_spectrum'',''modal_history'',''p_delta'',''unilateral_axial'',''material_static'')');
      IF definition=original THEN RAISE EXCEPTION 'publication guard shape differs'; END IF;
      EXECUTE definition;
    END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.axial_publication_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.axial_publication_guard', 'fea.material_static_publication_guard'),
            '''unilateral_axial''', '''material_static''');
        END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.axial_commit_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.axial_commit_guard', 'fea.material_static_commit_guard'),
            '''unilateral_axial''', '''material_static''');
        END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.axial_output_commit_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.axial_output_commit_guard', 'fea.material_static_output_commit_guard'),
            '''unilateral_axial''', '''material_static''');
        END $$;

CREATE TRIGGER material_static_publication_guard BEFORE UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.material_static_publication_guard();

CREATE CONSTRAINT TRIGGER material_static_commit_guard AFTER UPDATE ON fea.artifacts
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.material_static_commit_guard();

CREATE CONSTRAINT TRIGGER material_static_output_commit_guard AFTER UPDATE ON fea.analysis_jobs
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.material_static_output_commit_guard();

UPDATE fea.alembic_version SET version_num='0020_material_static' WHERE fea.alembic_version.version_num = '0019_unilateral_tasks';

-- Running upgrade 0020_material_static -> 0021_layered_material

CREATE OR REPLACE FUNCTION fea.guard_material_static_task() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.kind='material_static' AND TG_OP='INSERT' AND NOT EXISTS(
        SELECT 1 FROM fea.analysis_plans p WHERE p.id=NEW.plan_id
        AND ROW(p.tenant_id,p.project_id,p.revision_id,p.plan_hash)
          IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_hash)
        AND p.payload->'request'->>'kind'='linear_static'
        AND p.payload->'solver'->>'engine' LIKE 'native-%%'
        AND p.payload->'execution'->'settings'->'compiler'->>'constraint_policy'='spatial_rigid_3d'
        AND coalesce(p.payload->'execution'->'mesh','null'::jsonb)='null'::jsonb
        AND ((NEW.task_payload->'definition'->>'material_policy'='fixed_geometry_bilinear_hinges'
          AND coalesce(NEW.task_payload->'definition'->'settings'->'constitutive'->'shells','[]'::jsonb)='[]'::jsonb)
          OR (NEW.task_payload->'definition'->>'material_policy'='fixed_geometry_j2_mitc4_layers'
          AND NEW.task_payload->'definition'->>'mass_policy'='not_used_in_static_material_path'
          AND NEW.task_payload->'definition'->>'transverse_shear'='elastic_layer_integrated_5_over_6'
          AND coalesce(NEW.task_payload->'definition'->'settings'->'constitutive'->'hinges','[]'::jsonb)='[]'::jsonb
          AND jsonb_array_length(NEW.task_payload->'definition'->'settings'->'constitutive'->'shells')>0))
        AND NEW.task_payload->>'source_plan_id'=p.id::text
        AND NEW.task_payload->>'source_plan_hash'=p.plan_hash
        AND NEW.task_payload->>'revision_id'=p.revision_id::text
        AND NEW.task_payload->>'compiled_hash'=p.payload->'execution'->>'compiled_hash'
        AND p.payload->'request'->'case_ids' ? (NEW.task_payload->'definition'->'settings'->>'case_id')
        AND (NEW.task_payload->'definition'->'settings'->>'preload_case_id' IS NULL
          OR p.payload->'request'->'case_ids' ? (NEW.task_payload->'definition'->'settings'->>'preload_case_id'))
        AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
        AND NEW.wall_ms BETWEEN 1 AND 120000
        AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
        AND NEW.memory_mib BETWEEN 32 AND 2048 AND NEW.max_attempts=1)
      THEN RAISE EXCEPTION 'invalid material-static input plan' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

UPDATE fea.alembic_version SET version_num='0021_layered_material' WHERE fea.alembic_version.version_num = '0020_material_static';

-- Running upgrade 0021_layered_material -> 0022_direct_history

DO $$ DECLARE previous text; BEGIN
      SELECT pg_get_expr(conbin,conrelid) INTO STRICT previous FROM pg_constraint
       WHERE conrelid='fea.analysis_jobs'::regclass AND conname='ck_jobs_kind';
      ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_jobs_kind;
      EXECUTE 'ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_jobs_kind CHECK (('
        || previous || ') OR (kind=''direct_history'' AND source_result_id IS NULL
        AND source_job_id IS NULL AND dependency_payload IS NULL AND task_payload IS NOT NULL
        AND (task_payload->>''version'') IS NOT DISTINCT FROM ''fea-direct-task/1''
        AND (task_output IS NULL OR (task_output->>''version'') IS NOT DISTINCT FROM ''fea-direct-output/1'')
        AND (state<>''succeeded'' OR task_output IS NOT NULL)))';
    END $$;

CREATE FUNCTION fea.guard_direct_history_task() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.kind='direct_history' AND TG_OP='INSERT' AND NOT EXISTS(
        SELECT 1 FROM fea.analysis_plans p WHERE p.id=NEW.plan_id
        AND ROW(p.tenant_id,p.project_id,p.revision_id,p.plan_hash)
          IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_hash)
        AND p.payload->'request'->>'kind'='linear_static'
        AND p.payload->'solver'->>'engine' LIKE 'native-%%'
        AND p.payload->'execution'->'settings'->'compiler'->>'constraint_policy'='spatial_rigid_3d'
        AND coalesce(p.payload->'execution'->'mesh','null'::jsonb)='null'::jsonb
        AND NEW.task_payload->'definition'->>'material_policy'='fixed_geometry_bilinear_hinge_dynamics'
        AND NEW.task_payload->'definition'->>'initial_state'='zero_displacement_zero_velocity_unstrained'
        AND NEW.task_payload->'definition'->>'line_search'='armijo_20_halvings_fixed_time_step'
        AND coalesce(NEW.task_payload->'definition'->'settings'->'constitutive'->'shells','[]'::jsonb)='[]'::jsonb
        AND NEW.task_payload->>'source_plan_id'=p.id::text
        AND NEW.task_payload->>'source_plan_hash'=p.plan_hash
        AND NEW.task_payload->>'revision_id'=p.revision_id::text
        AND NEW.task_payload->>'compiled_hash'=p.payload->'execution'->>'compiled_hash'
        AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
        AND NEW.wall_ms BETWEEN 1 AND 120000
        AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
        AND NEW.memory_mib BETWEEN 32 AND 2048 AND NEW.max_attempts=1)
      THEN RAISE EXCEPTION 'invalid direct-history input plan' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

CREATE TRIGGER a_direct_history_task_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.guard_direct_history_task();

DO $$ DECLARE definition text; original text; BEGIN
      SELECT pg_get_functiondef('fea.job_artifact_publication_guard()'::regprocedure) INTO original;
      definition := replace(original, 'j.kind IN (''response_spectrum'',''modal_history'',''p_delta'',''unilateral_axial'',''material_static'')',
        'j.kind IN (''response_spectrum'',''modal_history'',''p_delta'',''unilateral_axial'',''material_static'',''direct_history'')');
      IF definition=original THEN RAISE EXCEPTION 'publication guard shape differs'; END IF;
      EXECUTE definition;
    END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.material_static_publication_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.material_static_publication_guard', 'fea.direct_history_publication_guard'),
            '''material_static''', '''direct_history''');
        END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.material_static_commit_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.material_static_commit_guard', 'fea.direct_history_commit_guard'),
            '''material_static''', '''direct_history''');
        END $$;

DO $$ DECLARE definition text; BEGIN
          SELECT pg_get_functiondef('fea.material_static_output_commit_guard()'::regprocedure) INTO definition;
          EXECUTE replace(replace(definition, 'fea.material_static_output_commit_guard', 'fea.direct_history_output_commit_guard'),
            '''material_static''', '''direct_history''');
        END $$;

CREATE TRIGGER direct_history_publication_guard BEFORE UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.direct_history_publication_guard();

CREATE CONSTRAINT TRIGGER direct_history_commit_guard AFTER UPDATE ON fea.artifacts
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.direct_history_commit_guard();

CREATE CONSTRAINT TRIGGER direct_history_output_commit_guard AFTER UPDATE ON fea.analysis_jobs
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.direct_history_output_commit_guard();

UPDATE fea.alembic_version SET version_num='0022_direct_history' WHERE fea.alembic_version.version_num = '0021_layered_material';

-- Running upgrade 0022_direct_history -> 0023_direct_diagnostics

ALTER TABLE fea.analysis_jobs ADD COLUMN task_diagnostic jsonb;

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_direct_diagnostic CHECK (
      task_diagnostic IS NULL OR (kind='direct_history' AND state='failed' AND task_output IS NULL
      AND jsonb_typeof(task_diagnostic)='object' AND octet_length(task_diagnostic::text)<=65536));

CREATE FUNCTION fea.direct_diagnostic_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE previous jsonb;
    BEGIN
      IF TG_OP='UPDATE' THEN
        previous := OLD.task_diagnostic;
        IF previous IS NOT NULL AND NEW.task_diagnostic IS DISTINCT FROM previous THEN
          RAISE EXCEPTION 'direct failure trace is immutable' USING ERRCODE='23514';
        END IF;
      END IF;
      IF NEW.task_diagnostic IS NOT NULL AND NEW.task_diagnostic IS DISTINCT FROM previous
         AND NOT fea.is_queue_worker() THEN
        RAISE EXCEPTION 'direct trace requires fenced worker' USING ERRCODE='23514';
      END IF;
      RETURN NEW;
    END $$;

CREATE TRIGGER direct_diagnostic_guard BEFORE INSERT OR UPDATE ON fea.analysis_jobs
      FOR EACH ROW EXECUTE FUNCTION fea.direct_diagnostic_guard();

CREATE FUNCTION fea.direct_diagnostic_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.id AND j.task_diagnostic IS NOT NULL)
         AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a
           ON a.id=(j.task_diagnostic->>'attempt_id')::uuid
           AND ROW(a.tenant_id,a.project_id,a.job_id,a.fencing_token)
             IS NOT DISTINCT FROM ROW(j.tenant_id,j.project_id,j.id,j.fencing_token)
           WHERE j.id=NEW.id AND j.kind='direct_history' AND j.state='failed' AND a.state='failed'
           AND j.task_output IS NULL AND j.task_diagnostic->'report'->>'version'='fea-direct-failure/1'
           AND j.task_diagnostic->'report'->>'revision_id'=j.revision_id::text
           AND j.task_diagnostic->'report'->>'compiled_hash'=j.task_payload->>'compiled_hash'
           AND j.task_diagnostic->'report'->>'runtime_source_hash'=j.task_payload->>'runtime_source_hash'
           AND j.task_diagnostic->'report'->'diagnostic'->>'error_code'=j.error_code
           AND j.task_diagnostic->'report'->'diagnostic'->>'state_policy'='uncommitted_trial_discarded')
      THEN RAISE EXCEPTION 'direct failure trace lineage differs' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

CREATE CONSTRAINT TRIGGER direct_diagnostic_commit_guard AFTER INSERT OR UPDATE ON fea.analysis_jobs
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fea.direct_diagnostic_commit_guard();

UPDATE fea.alembic_version SET version_num='0023_direct_diagnostics' WHERE fea.alembic_version.version_num = '0022_direct_history';

-- Running upgrade 0023_direct_diagnostics -> 0024_task_guard_precedence

DO $$ DECLARE original text; definition text; BEGIN
          SELECT pg_get_functiondef('fea.guard_pdelta_task()'::regprocedure) INTO original;
          definition := replace(original,
            'NEW.task_payload->''settings''->''case_ids'' <@ p.payload->''request''->''case_ids''',
            '(NEW.task_payload->''settings''->''case_ids'') <@ (p.payload->''request''->''case_ids'')');
          IF definition=original THEN RAISE EXCEPTION 'task containment guard shape differs'; END IF;
          EXECUTE definition;
        END $$;

DO $$ DECLARE original text; definition text; BEGIN
          SELECT pg_get_functiondef('fea.guard_axial_task()'::regprocedure) INTO original;
          definition := replace(original,
            'NEW.task_payload->''settings''->''case_ids'' <@ p.payload->''request''->''case_ids''',
            '(NEW.task_payload->''settings''->''case_ids'') <@ (p.payload->''request''->''case_ids'')');
          IF definition=original THEN RAISE EXCEPTION 'task containment guard shape differs'; END IF;
          EXECUTE definition;
        END $$;

UPDATE fea.alembic_version SET version_num='0024_task_guard_precedence' WHERE fea.alembic_version.version_num = '0023_direct_diagnostics';

-- Running upgrade 0024_task_guard_precedence -> 0025_pdelta_diagnostics

ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_direct_diagnostic;

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_direct_diagnostic CHECK (
      task_diagnostic IS NULL OR (kind IN ('direct_history','p_delta') AND state='failed' AND task_output IS NULL
      AND jsonb_typeof(task_diagnostic)='object' AND octet_length(task_diagnostic::text)<=65536));

CREATE OR REPLACE FUNCTION fea.direct_diagnostic_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.id AND j.task_diagnostic IS NOT NULL)
         AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a
           ON a.id=(j.task_diagnostic->>'attempt_id')::uuid
           AND ROW(a.tenant_id,a.project_id,a.job_id,a.fencing_token)
             IS NOT DISTINCT FROM ROW(j.tenant_id,j.project_id,j.id,j.fencing_token)
           WHERE j.id=NEW.id AND j.kind IN ('direct_history','p_delta') AND j.state='failed' AND a.state='failed'
           AND j.task_output IS NULL AND ((j.kind='direct_history' AND j.task_diagnostic->'report'->>'version'='fea-direct-failure/1')
             OR (j.kind='p_delta' AND j.task_diagnostic->'report'->>'version'='fea-pdelta-failure/1'))
           AND j.task_diagnostic->'report'->>'revision_id'=j.revision_id::text
           AND j.task_diagnostic->'report'->>'compiled_hash'=j.task_payload->>'compiled_hash'
           AND j.task_diagnostic->'report'->>'runtime_source_hash'=j.task_payload->>'runtime_source_hash'
           AND j.task_diagnostic->'report'->'diagnostic'->>'error_code'=j.error_code
           AND j.task_diagnostic->'report'->'diagnostic'->>'state_policy'='uncommitted_trial_discarded')
      THEN RAISE EXCEPTION 'direct failure trace lineage differs' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

UPDATE fea.alembic_version SET version_num='0025_pdelta_diagnostics' WHERE fea.alembic_version.version_num = '0024_task_guard_precedence';

-- Running upgrade 0025_pdelta_diagnostics -> 0026_axial_diagnostics

ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_direct_diagnostic;

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_direct_diagnostic CHECK (
      task_diagnostic IS NULL OR (kind IN ('direct_history','p_delta','unilateral_axial') AND state='failed' AND task_output IS NULL
      AND jsonb_typeof(task_diagnostic)='object' AND octet_length(task_diagnostic::text)<=65536));

CREATE OR REPLACE FUNCTION fea.direct_diagnostic_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.id AND j.task_diagnostic IS NOT NULL)
         AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a
           ON a.id=(j.task_diagnostic->>'attempt_id')::uuid
           AND ROW(a.tenant_id,a.project_id,a.job_id,a.fencing_token)
             IS NOT DISTINCT FROM ROW(j.tenant_id,j.project_id,j.id,j.fencing_token)
           WHERE j.id=NEW.id AND j.kind IN ('direct_history','p_delta','unilateral_axial') AND j.state='failed' AND a.state='failed'
           AND j.task_output IS NULL AND ((j.kind='direct_history' AND j.task_diagnostic->'report'->>'version'='fea-direct-failure/1')
             OR (j.kind='p_delta' AND j.task_diagnostic->'report'->>'version'='fea-pdelta-failure/1')
             OR (j.kind='unilateral_axial' AND j.task_diagnostic->'report'->>'version'='fea-axial-failure/1'))
           AND j.task_diagnostic->'report'->>'revision_id'=j.revision_id::text
           AND j.task_diagnostic->'report'->>'compiled_hash'=j.task_payload->>'compiled_hash'
           AND j.task_diagnostic->'report'->>'runtime_source_hash'=j.task_payload->>'runtime_source_hash'
           AND j.task_diagnostic->'report'->'diagnostic'->>'error_code'=j.error_code
           AND j.task_diagnostic->'report'->'diagnostic'->>'state_policy'='uncommitted_trial_discarded')
      THEN RAISE EXCEPTION 'direct failure trace lineage differs' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

UPDATE fea.alembic_version SET version_num='0026_axial_diagnostics' WHERE fea.alembic_version.version_num = '0025_pdelta_diagnostics';

-- Running upgrade 0026_axial_diagnostics -> 0027_material_static_diagnostics

ALTER TABLE fea.analysis_jobs DROP CONSTRAINT ck_direct_diagnostic;

ALTER TABLE fea.analysis_jobs ADD CONSTRAINT ck_direct_diagnostic CHECK (
      task_diagnostic IS NULL OR (kind IN ('direct_history','p_delta','unilateral_axial','material_static') AND state='failed' AND task_output IS NULL
      AND jsonb_typeof(task_diagnostic)='object' AND octet_length(task_diagnostic::text)<=65536));

CREATE OR REPLACE FUNCTION fea.direct_diagnostic_commit_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=NEW.id AND j.task_diagnostic IS NOT NULL)
         AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j JOIN fea.job_attempts a
           ON a.id=(j.task_diagnostic->>'attempt_id')::uuid
           AND ROW(a.tenant_id,a.project_id,a.job_id,a.fencing_token)
             IS NOT DISTINCT FROM ROW(j.tenant_id,j.project_id,j.id,j.fencing_token)
           WHERE j.id=NEW.id AND j.kind IN ('direct_history','p_delta','unilateral_axial','material_static') AND j.state='failed' AND a.state='failed'
           AND j.task_output IS NULL AND ((j.kind='direct_history' AND j.task_diagnostic->'report'->>'version'='fea-direct-failure/1')
             OR (j.kind='p_delta' AND j.task_diagnostic->'report'->>'version'='fea-pdelta-failure/1')
             OR (j.kind='unilateral_axial' AND j.task_diagnostic->'report'->>'version'='fea-axial-failure/1')
             OR (j.kind='material_static' AND j.task_diagnostic->'report'->>'version'='fea-material-static-failure/1'))
           AND j.task_diagnostic->'report'->>'revision_id'=j.revision_id::text
           AND j.task_diagnostic->'report'->>'compiled_hash'=j.task_payload->>'compiled_hash'
           AND j.task_diagnostic->'report'->>'runtime_source_hash'=j.task_payload->>'runtime_source_hash'
           AND j.task_diagnostic->'report'->'diagnostic'->>'error_code'=j.error_code
           AND j.task_diagnostic->'report'->'diagnostic'->>'state_policy'='uncommitted_trial_discarded')
      THEN RAISE EXCEPTION 'direct failure trace lineage differs' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;

UPDATE fea.alembic_version SET version_num='0027_material_static_diagnostics' WHERE fea.alembic_version.version_num = '0026_axial_diagnostics';

COMMIT;

