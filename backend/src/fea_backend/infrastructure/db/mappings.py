"""Independent relational mappings; migrations freeze their own historical DDL."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from fea_backend.infrastructure.db.base import Base as Base
from fea_backend.infrastructure.db.base import ProjectOwned as ProjectOwned

# Register the additive queue mappings in the one metadata registry, including Alembic.
from fea_backend.infrastructure.db.job_mappings import (
    AttemptRow as AttemptRow,
)
from fea_backend.infrastructure.db.job_mappings import (
    EventRow as EventRow,
)
from fea_backend.infrastructure.db.job_mappings import (
    JobRow as JobRow,
)
from fea_backend.infrastructure.db.job_mappings import (
    LedgerRow as LedgerRow,
)
from fea_backend.infrastructure.db.job_mappings import (
    PlanRow as PlanRow,
)
from fea_backend.infrastructure.db.job_mappings import (
    ProjectBudgetRow as ProjectBudgetRow,
)
from fea_backend.infrastructure.db.job_mappings import (
    TenantBudgetRow as TenantBudgetRow,
)
from fea_backend.infrastructure.db.result_mappings import ResultSetRow as ResultSetRow


class ModelProposalRow(ProjectOwned, Base):
    __tablename__ = "model_proposals"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    model_id: Mapped[UUID] = mapped_column(Uuid)
    branch_id: Mapped[UUID] = mapped_column(Uuid)
    base_revision_id: Mapped[UUID] = mapped_column(Uuid)
    created_by: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    proposal_hash: Mapped[str] = mapped_column(String(71))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "id", name="uq_proposal_scope"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id", "branch_id"],
            [f"fea.model_branches.{v}" for v in ("tenant_id", "project_id", "model_id", "id")],
            name="fk_proposal_branch",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id", "base_revision_id"],
            [f"fea.model_revisions.{v}" for v in ("tenant_id", "project_id", "model_id", "id")],
            name="fk_proposal_base",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["fea.memberships.tenant_id", "fea.memberships.user_id"],
            name="fk_proposal_creator",
        ),
        CheckConstraint("jsonb_typeof(payload)='object'", name="payload_object"),
    )


class ToolCheckRow(ProjectOwned, Base):
    __tablename__ = "project_tool_checks"
    tenant_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    created_by: Mapped[UUID] = mapped_column(Uuid)
    request_id: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    tool_id: Mapped[str] = mapped_column(String(64))
    target_kind: Mapped[str] = mapped_column(String(16))
    target_reference: Mapped[str] = mapped_column(String(160))
    input_version: Mapped[int] = mapped_column(Integer)
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "created_by", "request_id",
                         name="uq_tool_check_request"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"], ["fea.projects.tenant_id", "fea.projects.id"],
            name="fk_tool_check_project",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"], ["fea.memberships.tenant_id", "fea.memberships.user_id"],
            name="fk_tool_check_creator",
        ),
        CheckConstraint("number > 0", name="number"),
        CheckConstraint("target_kind IN ('component','substructure','project')", name="kind"),
        CheckConstraint("btrim(target_reference) <> ''", name="reference"),
        CheckConstraint("input_version > 0", name="version"),
        CheckConstraint(
            "jsonb_typeof(inputs) = 'object' AND inputs <> '{}'::jsonb "
            "AND octet_length(inputs::text) <= 65536",
            name="inputs",
        ),
    )


class ProposalApplicationRow(ProjectOwned, Base):
    __tablename__ = "proposal_applications"
    proposal_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    model_id: Mapped[UUID] = mapped_column(Uuid)
    revision_id: Mapped[UUID] = mapped_column(Uuid)
    applied_by: Mapped[UUID] = mapped_column(Uuid)
    key_hash: Mapped[str] = mapped_column(String(71))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "project_id", "applied_by", "key_hash", name="uq_proposal_apply_key"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "proposal_id"],
            [
                "fea.model_proposals.tenant_id",
                "fea.model_proposals.project_id",
                "fea.model_proposals.id",
            ],
            name="fk_application_proposal",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id", "revision_id"],
            [f"fea.model_revisions.{v}" for v in ("tenant_id", "project_id", "model_id", "id")],
            name="fk_application_revision",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "applied_by"],
            ["fea.memberships.tenant_id", "fea.memberships.user_id"],
            name="fk_application_actor",
        ),
        CheckConstraint("jsonb_typeof(payload)='object'", name="payload_object"),
    )


class UserRow(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    external_subject: Mapped[str] = mapped_column(String(255), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TenantRow(Base):
    __tablename__ = "tenants"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    __table_args__ = (CheckConstraint("btrim(name) <> ''", name="name"),)


class MembershipRow(Base):
    __tablename__ = "memberships"
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("fea.tenants.id"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("fea.users.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    __table_args__ = (
        CheckConstraint("role IN ('owner','admin','editor','analyst','viewer')", name="role"),
    )


class ProjectRow(Base):
    __tablename__ = "projects"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("fea.tenants.id"))
    name: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"], ["fea.memberships.tenant_id", "fea.memberships.user_id"]
        ),
        CheckConstraint("btrim(name) <> ''", name="name"),
        Index("ix_projects_tenant_created", "tenant_id", "created_at"),
    )


class ProjectMembershipRow(Base):
    __tablename__ = "project_memberships"
    tenant_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    role: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "project_id"], ["fea.projects.tenant_id", "fea.projects.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "user_id"], ["fea.memberships.tenant_id", "fea.memberships.user_id"]
        ),
        CheckConstraint("role IN ('owner','admin','editor','analyst','viewer')", name="role"),
    )


class ArtifactRow(ProjectOwned, Base):
    __tablename__ = "artifacts"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    created_by: Mapped[UUID] = mapped_column(Uuid)
    model_id: Mapped[UUID | None] = mapped_column(Uuid)
    revision_id: Mapped[UUID | None] = mapped_column(Uuid)
    job_id: Mapped[UUID | None] = mapped_column(Uuid)
    attempt_id: Mapped[UUID | None] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(20))
    format: Mapped[str] = mapped_column(String(8))
    media_type: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(20))
    storage_key: Mapped[str] = mapped_column(String(256))
    store_id: Mapped[str] = mapped_column(String(128))
    byte_length: Mapped[int | None] = mapped_column(BigInteger)
    checksum: Mapped[str | None] = mapped_column(String(71))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "id", name="uq_artifacts_scope"),
        UniqueConstraint("store_id", "storage_key", name="uq_artifacts_storage"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "revision_id", "job_id"],
            [
                "fea.analysis_jobs.tenant_id",
                "fea.analysis_jobs.project_id",
                "fea.analysis_jobs.revision_id",
                "fea.analysis_jobs.id",
            ],
            name="fk_artifact_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "job_id", "attempt_id"],
            [
                "fea.job_attempts.tenant_id",
                "fea.job_attempts.project_id",
                "fea.job_attempts.job_id",
                "fea.job_attempts.id",
            ],
            name="fk_artifact_attempt",
        ),
        CheckConstraint(
            "job_id IS NULL OR (revision_id IS NOT NULL AND attempt_id IS NOT NULL)",
            name="job_context",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"],
            ["fea.projects.tenant_id", "fea.projects.id"],
            name="fk_artifacts_project",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["fea.memberships.tenant_id", "fea.memberships.user_id"],
            name="fk_artifacts_creator",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id"],
            ["fea.models.tenant_id", "fea.models.project_id", "fea.models.id"],
            name="fk_artifacts_model",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id", "revision_id"],
            [
                "fea.model_revisions.tenant_id",
                "fea.model_revisions.project_id",
                "fea.model_revisions.model_id",
                "fea.model_revisions.id",
            ],
            name="fk_artifacts_revision",
        ),
        CheckConstraint(
            "kind IN ('input','diagnostic','result_field','result_manifest','result_export')",
            name="kind",
        ),
        CheckConstraint("format IN ('json','npy','npz','bin','csv')", name="format"),
        CheckConstraint(
            "state IN ('uploading','staged','published','failed','corrupt','deleting','deleted')",
            name="state",
        ),
        CheckConstraint("byte_length IS NULL OR byte_length>=0", name="length"),
        CheckConstraint("checksum IS NULL OR checksum ~ '^sha256:[0-9a-f]{64}$'", name="checksum"),
        CheckConstraint("(model_id IS NULL)=(revision_id IS NULL)", name="revision_pair"),
        CheckConstraint(
            "state NOT IN ('staged','published','corrupt') "
            "OR (byte_length IS NOT NULL AND checksum IS NOT NULL)",
            name="complete",
        ),
        CheckConstraint(
            "storage_key ~ '^[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}/"
            "[a-f0-9]{32}[.](json|npy|npz|bin|csv)$' "
            "AND split_part(storage_key,'/',1)=replace(tenant_id::text,'-','') "
            "AND split_part(storage_key,'/',2)=replace(project_id::text,'-','')",
            name="storage_scope",
        ),
        Index("ix_artifacts_attempt_state", "tenant_id", "project_id", "attempt_id", "state", "id"),
    )


class ModelRow(ProjectOwned, Base):
    __tablename__ = "models"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    dimension: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "id"),
        UniqueConstraint("tenant_id", "project_id", "id", "dimension"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"], ["fea.projects.tenant_id", "fea.projects.id"]
        ),
        CheckConstraint("dimension IN (2,3)", name="dimension"),
        CheckConstraint("btrim(name) <> ''", name="name"),
        Index("ix_models_project", "tenant_id", "project_id"),
    )


class BranchRow(ProjectOwned, Base):
    __tablename__ = "model_branches"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    model_id: Mapped[UUID] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(String(200))
    head_revision_id: Mapped[UUID | None] = mapped_column(Uuid)
    version: Mapped[int] = mapped_column(Integer, server_default="0")
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "model_id", "id"),
        UniqueConstraint("tenant_id", "project_id", "model_id", "name"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id"],
            ["fea.models.tenant_id", "fea.models.project_id", "fea.models.id"],
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id", "head_revision_id"],
            [
                "fea.model_revisions.tenant_id",
                "fea.model_revisions.project_id",
                "fea.model_revisions.model_id",
                "fea.model_revisions.id",
            ],
            name="fk_branches_head_revision",
            use_alter=True,
        ),
        CheckConstraint("version >= 0", name="version"),
        CheckConstraint("btrim(name) <> ''", name="name"),
    )


class DraftRow(ProjectOwned, Base):
    __tablename__ = "model_drafts"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    model_id: Mapped[UUID] = mapped_column(Uuid)
    branch_id: Mapped[UUID] = mapped_column(Uuid)
    source_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer, server_default="0")
    source_profile: Mapped[str | None] = mapped_column(String(100))
    source_bytes: Mapped[bytes | None] = mapped_column(LargeBinary)
    base_revision_id: Mapped[UUID | None] = mapped_column(Uuid)
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "branch_id"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id", "branch_id"],
            [
                "fea.model_branches.tenant_id",
                "fea.model_branches.project_id",
                "fea.model_branches.model_id",
                "fea.model_branches.id",
            ],
        ),
        CheckConstraint("version >= 0", name="version"),
        CheckConstraint("jsonb_typeof(source_json) = 'object'", name="source_object"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id", "base_revision_id"],
            [
                "fea.model_revisions.tenant_id",
                "fea.model_revisions.project_id",
                "fea.model_revisions.model_id",
                "fea.model_revisions.id",
            ],
            name="fk_drafts_base_revision",
        ),
        CheckConstraint(
            "source_bytes IS NULL OR convert_from(source_bytes,'UTF8')::jsonb = source_json",
            name="source_bytes",
        ),
    )


class RevisionRow(ProjectOwned, Base):
    __tablename__ = "model_revisions"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    model_id: Mapped[UUID] = mapped_column(Uuid)
    branch_id: Mapped[UUID] = mapped_column(Uuid)
    base_revision_id: Mapped[UUID | None] = mapped_column(Uuid)
    dimension: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    source_profile: Mapped[str] = mapped_column(String(100))
    schema_version: Mapped[str] = mapped_column(String(50))
    canonicalizer_version: Mapped[str] = mapped_column(String(50))
    source_hash: Mapped[str] = mapped_column(String(71))
    content_hash: Mapped[str] = mapped_column(String(71))
    source_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    canonical_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    library_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    source_bytes: Mapped[bytes] = mapped_column(LargeBinary)
    canonical_bytes: Mapped[bytes] = mapped_column(LargeBinary)
    publication_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default="'{}'::jsonb"
    )
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "model_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id", "dimension"],
            [
                "fea.models.tenant_id",
                "fea.models.project_id",
                "fea.models.id",
                "fea.models.dimension",
            ],
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id", "branch_id"],
            [
                "fea.model_branches.tenant_id",
                "fea.model_branches.project_id",
                "fea.model_branches.model_id",
                "fea.model_branches.id",
            ],
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id", "base_revision_id"],
            [
                "fea.model_revisions.tenant_id",
                "fea.model_revisions.project_id",
                "fea.model_revisions.model_id",
                "fea.model_revisions.id",
            ],
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"], ["fea.memberships.tenant_id", "fea.memberships.user_id"]
        ),
        CheckConstraint("schema_version = 'fea-model/1.0'", name="schema_version"),
        CheckConstraint("canonicalizer_version = 'fea-canonical-json/1'", name="canonicalizer"),
        CheckConstraint("jsonb_typeof(source_json) = 'object'", name="source_object"),
        CheckConstraint("jsonb_typeof(canonical_json) = 'object'", name="canonical_object"),
        CheckConstraint("jsonb_typeof(library_snapshot) = 'object'", name="library_object"),
        CheckConstraint("btrim(source_profile) <> ''", name="source_profile"),
        CheckConstraint("jsonb_typeof(publication_metadata) = 'object'", name="publication_object"),
        CheckConstraint(
            "library_snapshot = COALESCE(source_json -> 'library', '{}'::jsonb)",
            name="library_snapshot",
        ),
        CheckConstraint(
            "source_hash = 'sha256:' || encode(sha256(source_bytes), 'hex')", name="source_hash"
        ),
        CheckConstraint(
            "content_hash = 'sha256:' || encode(sha256(canonical_bytes), 'hex')",
            name="content_hash",
        ),
        CheckConstraint(
            "convert_from(source_bytes, 'UTF8')::jsonb = source_json", name="source_bytes"
        ),
        CheckConstraint(
            "(convert_from(canonical_bytes, 'UTF8')::jsonb -> 'model') "
            "IS NOT DISTINCT FROM canonical_json",
            name="canonical_bytes",
        ),
        CheckConstraint(
            "(convert_from(canonical_bytes, 'UTF8')::jsonb ->> 'canonicalizer') "
            "IS NOT DISTINCT FROM canonicalizer_version",
            name="bytes_canonicalizer",
        ),
        CheckConstraint(
            "(canonical_json ->> 'schema_version') IS NOT DISTINCT FROM schema_version",
            name="canonical_schema",
        ),
        CheckConstraint(
            "(canonical_json ->> 'dimension') IS NOT DISTINCT FROM dimension::text",
            name="canonical_dimension",
        ),
        Index("ix_revisions_project_created", "tenant_id", "project_id", "created_at"),
        Index(
            "ix_revisions_model_history", "tenant_id", "project_id", "model_id", "created_at", "id"
        ),
    )


class IdentityBindingRow(Base):
    __tablename__ = "identity_bindings"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("fea.users.id"))
    issuer: Mapped[str] = mapped_column(String(512))
    subject: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    __table_args__ = (UniqueConstraint("issuer", "subject"),)


class CredentialRow(Base):
    __tablename__ = "auth_credentials"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("fea.users.id"))
    tenant_id: Mapped[UUID] = mapped_column(Uuid)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list[str]] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "user_id"], ["fea.memberships.tenant_id", "fea.memberships.user_id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"], ["fea.projects.tenant_id", "fea.projects.id"]
        ),
        CheckConstraint("kind IN ('local','service')", name="kind"),
        CheckConstraint("kind <> 'service' OR project_id IS NOT NULL", name="service_project"),
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash"),
        CheckConstraint(
            "jsonb_typeof(scopes) = 'array' AND jsonb_array_length(scopes)>0", name="scopes"
        ),
    )


class RuntimeServiceRow(Base):
    __tablename__ = "runtime_services"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    component: Mapped[str] = mapped_column(String(16))
    store_id: Mapped[str] = mapped_column(String(80))
    registry_hash: Mapped[str] = mapped_column(String(71))
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("component IN ('worker','scheduler')", name="component"),
        CheckConstraint("expires_at > heartbeat_at", name="expiry"),
    )


class ResultTombstoneRow(Base):
    __tablename__ = "result_tombstones"
    result_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(Uuid)
    project_id: Mapped[UUID] = mapped_column(Uuid)
    created_by: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    manifest_id: Mapped[UUID] = mapped_column(Uuid)
    fields_id: Mapped[UUID] = mapped_column(Uuid)
    raw_id: Mapped[UUID] = mapped_column(Uuid)
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "result_id"],
            ["fea.result_sets.tenant_id", "fea.result_sets.project_id", "fea.result_sets.id"],
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"], ["fea.memberships.tenant_id", "fea.memberships.user_id"]
        ),
        *(
            ForeignKeyConstraint(
                ["tenant_id", "project_id", field],
                ["fea.artifacts.tenant_id", "fea.artifacts.project_id", "fea.artifacts.id"],
            )
            for field in ("manifest_id", "fields_id", "raw_id")
        ),
    )


class MaintenanceAuditRow(Base):
    __tablename__ = "maintenance_audit"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    action: Mapped[str] = mapped_column(String(24))
    tenant_id: Mapped[UUID | None] = mapped_column(Uuid)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
    __table_args__ = (CheckConstraint("jsonb_typeof(details)='object'", name="details_object"),)
