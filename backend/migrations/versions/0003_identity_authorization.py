"""Project authorization and private identity storage. Frozen PostgreSQL DDL."""

import sqlalchemy as sa
from alembic import op

revision = "0003_identity_authorization"
down_revision = "0002_model_storage"
branch_labels = None
depends_on = None
STATEMENTS = (
    """
ALTER TABLE fea.project_memberships ADD COLUMN active boolean NOT NULL DEFAULT true
    """,
    """
CREATE TABLE fea.identity_bindings (
	id UUID NOT NULL, 
	user_id UUID NOT NULL, 
	issuer VARCHAR(512) NOT NULL, 
	subject VARCHAR(255) NOT NULL, 
	active BOOLEAN DEFAULT 'true' NOT NULL, 
	CONSTRAINT pk_identity_bindings PRIMARY KEY (id), 
	CONSTRAINT uq_identity_bindings_issuer_subject UNIQUE (issuer, subject), 
	CONSTRAINT fk_identity_bindings_user_id_users FOREIGN KEY(user_id) REFERENCES fea.users (id)
)
    """,
    """
ALTER TABLE fea.identity_bindings ENABLE ROW LEVEL SECURITY
    """,
    """
REVOKE ALL ON fea.identity_bindings FROM PUBLIC
    """,
    """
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
)
    """,
    """
ALTER TABLE fea.auth_credentials ENABLE ROW LEVEL SECURITY
    """,
    """
REVOKE ALL ON fea.auth_credentials FROM PUBLIC
    """,
    """
CREATE FUNCTION fea.authenticate_token(wanted_hash text)
RETURNS TABLE(credential_id uuid,user_id uuid,tenant_id uuid,project_id uuid,
kind text,scopes jsonb,expires_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea AS $$
SELECT c.id,c.user_id,c.tenant_id,c.project_id,c.kind::text,c.scopes,c.expires_at
FROM fea.auth_credentials c WHERE c.token_hash=wanted_hash
AND c.revoked_at IS NULL AND c.expires_at>statement_timestamp() $$
    """,
    """
REVOKE ALL ON FUNCTION fea.authenticate_token(text) FROM PUBLIC
    """,
    """
CREATE FUNCTION fea.resolve_identity(wanted_issuer text,wanted_subject text)
RETURNS TABLE(user_id uuid,binding_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea AS $$
SELECT b.user_id,b.id FROM fea.identity_bindings b
WHERE b.issuer=wanted_issuer AND b.subject=wanted_subject AND b.active $$
    """,
    """
REVOKE ALL ON FUNCTION fea.resolve_identity(text,text) FROM PUBLIC
    """,
    """
CREATE FUNCTION fea.credential_allows(t uuid,p uuid,a text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea AS $$
SELECT nullif(current_setting('fea.credential_id',true),'') IS NULL OR EXISTS(
SELECT 1 FROM fea.auth_credentials c
WHERE c.id=nullif(current_setting('fea.credential_id',true),'')::uuid
AND c.user_id=fea.context_principal() AND c.tenant_id=t
AND (c.project_id IS NULL OR c.project_id=p) AND c.scopes ? a
AND c.revoked_at IS NULL AND c.expires_at>statement_timestamp()) $$
    """,
    """
CREATE FUNCTION fea.identity_alive() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,fea AS $$
SELECT (nullif(current_setting('fea.identity_expires_at',true),'') IS NULL
OR
nullif(current_setting('fea.identity_expires_at',true),'')::timestamptz>statement_timestamp())
AND (nullif(current_setting('fea.binding_id',true),'') IS NULL OR EXISTS(
SELECT 1 FROM fea.identity_bindings b
WHERE b.id=nullif(current_setting('fea.binding_id',true),'')::uuid
AND b.user_id=fea.context_principal() AND b.active)) $$
    """,
    """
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
ELSE '{}'::text[] END) $$
    """,
    """
DROP POLICY scope_access ON fea.memberships
    """,
    """
CREATE POLICY scope_access ON fea.memberships
USING(user_id=fea.context_principal()
AND (fea.context_tenant() IS NULL OR tenant_id=fea.context_tenant()))
WITH CHECK(user_id=fea.context_principal() AND tenant_id=fea.context_tenant())
    """,
    """
DROP POLICY scope_access ON fea.project_memberships
    """,
    """
CREATE POLICY scope_access ON fea.project_memberships
USING(user_id=fea.context_principal() AND project_id=fea.context_project()
AND (fea.context_tenant() IS NULL OR tenant_id=fea.context_tenant()))
WITH CHECK(user_id=fea.context_principal() AND project_id=fea.context_project()
AND tenant_id=fea.context_tenant())
    """,
    """
CREATE FUNCTION fea.can_project(t uuid,p uuid,a text) RETURNS boolean LANGUAGE sql STABLE AS $$
SELECT p=fea.context_project() AND (fea.context_tenant() IS NULL OR t=fea.context_tenant())
AND fea.identity_alive() AND fea.credential_allows(t,p,a) AND EXISTS(
SELECT 1 FROM fea.memberships m LEFT JOIN fea.project_memberships pm
ON pm.tenant_id=m.tenant_id AND pm.user_id=m.user_id AND pm.project_id=p AND pm.active
WHERE m.tenant_id=t AND m.user_id=fea.context_principal() AND m.active
AND fea.role_allows(m.role,a)
AND (m.role IN ('owner','admin') OR fea.role_allows(pm.role,a))) $$
    """,
    """
DROP POLICY scope_access ON fea.projects
    """,
    """
CREATE POLICY scoped_read ON fea.projects FOR SELECT USING (EXISTS(SELECT 1 FROM
unnest(ARRAY['analysis:cancel','analysis:cancel:any','analysis:submit','model:read','model:write','optimization:run','project:manage','proposal:apply','results:export','results:read'])
a WHERE fea.can_project(tenant_id,id,a)))
    """,
    """
CREATE POLICY scoped_insert ON fea.projects FOR INSERT WITH CHECK
(fea.can_project(tenant_id,id,'project:manage') AND created_by=fea.context_principal())
    """,
    """
CREATE POLICY scoped_update ON fea.projects FOR UPDATE USING
(fea.can_project(tenant_id,id,'project:manage')) WITH CHECK
(fea.can_project(tenant_id,id,'project:manage'))
    """,
    """
CREATE POLICY scoped_delete ON fea.projects FOR DELETE USING
(fea.can_project(tenant_id,id,'project:manage'))
    """,
    """
DROP POLICY scope_access ON fea.models
    """,
    """
CREATE POLICY scoped_read ON fea.models FOR SELECT USING
(fea.can_project(tenant_id,project_id,'model:read'))
    """,
    """
CREATE POLICY scoped_insert ON fea.models FOR INSERT WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'))
    """,
    """
CREATE POLICY scoped_update ON fea.models FOR UPDATE USING
(fea.can_project(tenant_id,project_id,'model:write')) WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'))
    """,
    """
CREATE POLICY scoped_delete ON fea.models FOR DELETE USING
(fea.can_project(tenant_id,project_id,'model:write'))
    """,
    """
DROP POLICY scope_access ON fea.model_branches
    """,
    """
CREATE POLICY scoped_read ON fea.model_branches FOR SELECT USING
(fea.can_project(tenant_id,project_id,'model:read'))
    """,
    """
CREATE POLICY scoped_insert ON fea.model_branches FOR INSERT WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'))
    """,
    """
CREATE POLICY scoped_update ON fea.model_branches FOR UPDATE USING
(fea.can_project(tenant_id,project_id,'model:write')) WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'))
    """,
    """
CREATE POLICY scoped_delete ON fea.model_branches FOR DELETE USING
(fea.can_project(tenant_id,project_id,'model:write'))
    """,
    """
DROP POLICY scope_access ON fea.model_drafts
    """,
    """
CREATE POLICY scoped_read ON fea.model_drafts FOR SELECT USING
(fea.can_project(tenant_id,project_id,'model:read'))
    """,
    """
CREATE POLICY scoped_insert ON fea.model_drafts FOR INSERT WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'))
    """,
    """
CREATE POLICY scoped_update ON fea.model_drafts FOR UPDATE USING
(fea.can_project(tenant_id,project_id,'model:write')) WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'))
    """,
    """
CREATE POLICY scoped_delete ON fea.model_drafts FOR DELETE USING
(fea.can_project(tenant_id,project_id,'model:write'))
    """,
    """
DROP POLICY scope_access ON fea.model_revisions
    """,
    """
CREATE POLICY scoped_read ON fea.model_revisions FOR SELECT USING
(fea.can_project(tenant_id,project_id,'model:read'))
    """,
    """
CREATE POLICY scoped_insert ON fea.model_revisions FOR INSERT WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write') AND created_by=fea.context_principal())
    """,
    """
CREATE POLICY scoped_update ON fea.model_revisions FOR UPDATE USING
(fea.can_project(tenant_id,project_id,'model:write')) WITH CHECK
(fea.can_project(tenant_id,project_id,'model:write'))
    """,
    """
CREATE POLICY scoped_delete ON fea.model_revisions FOR DELETE USING
(fea.can_project(tenant_id,project_id,'model:write'))
    """,
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    raise RuntimeError(
        "FORWARD_REPAIR_REQUIRED: restore a verified backup or add a repair migration"
    )
