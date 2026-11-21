"""Frozen PostgreSQL DDL; no imports of current ORM mappings.

Revision: 0001_identity_projects
"""

import sqlalchemy as sa
from alembic import op

revision = "0001_identity_projects"
down_revision = None
branch_labels = None
depends_on = None

STATEMENTS = (
    """

CREATE TABLE fea.users (
	id UUID NOT NULL, 
	external_subject VARCHAR(255) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_users PRIMARY KEY (id), 
	CONSTRAINT uq_users_external_subject UNIQUE (external_subject)
)
    
    """,
    """

CREATE TABLE fea.tenants (
	id UUID NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	CONSTRAINT pk_tenants PRIMARY KEY (id), 
	CONSTRAINT ck_tenants_name CHECK (btrim(name) <> '')
)
    
    """,
    """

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
)
    
    """,
    """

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
)
    
    """,
    """

CREATE INDEX ix_projects_tenant_created ON fea.projects (tenant_id, created_at)
    
    """,
    """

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
)
    
    """,
    """

CREATE FUNCTION fea.context_tenant() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT
nullif(current_setting('fea.tenant_id', true), '')::uuid $$
    
    """,
    """

CREATE FUNCTION fea.context_principal() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT
nullif(current_setting('fea.principal_id', true), '')::uuid $$
    
    """,
    """

CREATE FUNCTION fea.context_project() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT
nullif(current_setting('fea.project_id', true), '')::uuid $$
    
    """,
    """

CREATE FUNCTION fea.has_membership(t uuid) RETURNS boolean LANGUAGE sql STABLE AS $$ SELECT t =
fea.context_tenant() AND EXISTS (SELECT 1 FROM fea.memberships WHERE tenant_id = t AND user_id =
fea.context_principal() AND active) $$
    
    """,
    """

ALTER TABLE fea.users ENABLE ROW LEVEL SECURITY
    
    """,
    """

ALTER TABLE fea.users FORCE ROW LEVEL SECURITY
    
    """,
    """

CREATE POLICY scope_access ON fea.users USING (id = fea.context_principal() AND
fea.context_tenant() IS NOT NULL) WITH CHECK (id = fea.context_principal() AND
fea.context_tenant() IS NOT NULL)
    
    """,
    """

ALTER TABLE fea.tenants ENABLE ROW LEVEL SECURITY
    
    """,
    """

ALTER TABLE fea.tenants FORCE ROW LEVEL SECURITY
    
    """,
    """

CREATE POLICY scope_access ON fea.tenants USING (fea.has_membership(id)) WITH CHECK
(fea.has_membership(id))
    
    """,
    """

ALTER TABLE fea.memberships ENABLE ROW LEVEL SECURITY
    
    """,
    """

ALTER TABLE fea.memberships FORCE ROW LEVEL SECURITY
    
    """,
    """

CREATE POLICY scope_access ON fea.memberships USING (tenant_id = fea.context_tenant() AND
user_id = fea.context_principal()) WITH CHECK (tenant_id = fea.context_tenant() AND user_id =
fea.context_principal())
    
    """,
    """

ALTER TABLE fea.projects ENABLE ROW LEVEL SECURITY
    
    """,
    """

ALTER TABLE fea.projects FORCE ROW LEVEL SECURITY
    
    """,
    """

CREATE POLICY scope_access ON fea.projects USING (fea.has_membership(tenant_id) AND id =
fea.context_project()) WITH CHECK (fea.has_membership(tenant_id) AND id = fea.context_project())
    
    """,
    """

ALTER TABLE fea.project_memberships ENABLE ROW LEVEL SECURITY
    
    """,
    """

ALTER TABLE fea.project_memberships FORCE ROW LEVEL SECURITY
    
    """,
    """

CREATE POLICY scope_access ON fea.project_memberships USING (fea.has_membership(tenant_id) AND
project_id = fea.context_project()) WITH CHECK (fea.has_membership(tenant_id) AND project_id =
fea.context_project())
    
    """,
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    raise RuntimeError(
        "FORWARD_REPAIR_REQUIRED: restore a verified backup or add a repair migration"
    )
