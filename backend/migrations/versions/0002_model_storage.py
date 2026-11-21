"""Frozen PostgreSQL DDL; no imports of current ORM mappings.

Revision: 0002_model_storage
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_model_storage"
down_revision = "0001_identity_projects"
branch_labels = None
depends_on = None

STATEMENTS = (
    """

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
)
    
    """,
    """

CREATE INDEX ix_models_project ON fea.models (tenant_id, project_id)
    
    """,
    """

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
)
    
    """,
    """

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
)
    
    """,
    """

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
)
    
    """,
    """

CREATE INDEX ix_revisions_project_created ON fea.model_revisions (tenant_id, project_id,
created_at)
    
    """,
    """

ALTER TABLE fea.model_branches ADD CONSTRAINT fk_branches_head_revision FOREIGN KEY(tenant_id,
project_id, model_id, head_revision_id) REFERENCES fea.model_revisions (tenant_id, project_id,
model_id, id)
    
    """,
    """

CREATE FUNCTION fea.reject_revision_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
RAISE EXCEPTION 'IMMUTABLE_REVISION' USING ERRCODE = '55000'; END $$
    
    """,
    """

CREATE TRIGGER revision_immutable BEFORE UPDATE OR DELETE ON fea.model_revisions FOR EACH ROW
EXECUTE FUNCTION fea.reject_revision_mutation()
    
    """,
    """

ALTER TABLE fea.models ENABLE ROW LEVEL SECURITY
    
    """,
    """

ALTER TABLE fea.models FORCE ROW LEVEL SECURITY
    
    """,
    """

CREATE POLICY scope_access ON fea.models USING (fea.has_membership(tenant_id) AND project_id =
fea.context_project()) WITH CHECK (fea.has_membership(tenant_id) AND project_id =
fea.context_project())
    
    """,
    """

ALTER TABLE fea.model_branches ENABLE ROW LEVEL SECURITY
    
    """,
    """

ALTER TABLE fea.model_branches FORCE ROW LEVEL SECURITY
    
    """,
    """

CREATE POLICY scope_access ON fea.model_branches USING (fea.has_membership(tenant_id) AND
project_id = fea.context_project()) WITH CHECK (fea.has_membership(tenant_id) AND project_id =
fea.context_project())
    
    """,
    """

ALTER TABLE fea.model_drafts ENABLE ROW LEVEL SECURITY
    
    """,
    """

ALTER TABLE fea.model_drafts FORCE ROW LEVEL SECURITY
    
    """,
    """

CREATE POLICY scope_access ON fea.model_drafts USING (fea.has_membership(tenant_id) AND
project_id = fea.context_project()) WITH CHECK (fea.has_membership(tenant_id) AND project_id =
fea.context_project())
    
    """,
    """

ALTER TABLE fea.model_revisions ENABLE ROW LEVEL SECURITY
    
    """,
    """

ALTER TABLE fea.model_revisions FORCE ROW LEVEL SECURITY
    
    """,
    """

CREATE POLICY scope_access ON fea.model_revisions USING (fea.has_membership(tenant_id) AND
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
