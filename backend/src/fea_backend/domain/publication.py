"""Publication metadata is evidence about a revision, never a solver capability."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, JsonValue

from fea_backend.domain.models import CanonicalModel, Contract, Issue
from fea_backend.domain.persistence import Branch, Draft, Project, StoredModel


class ReadinessReport(Contract):
    validator_version: str
    content_hash: str | None
    checked_at: datetime
    structurally_valid: bool
    deep_validation: Literal["not_available", "checked"]
    # Analysis planning/capability checks belong to M07/M08, not publication.
    analysis_ready: Literal[False] = False
    issues: tuple[Issue, ...]


class RevisionMetadata(Contract):
    revision_id: UUID
    model_id: UUID
    branch_id: UUID
    base_revision_id: UUID | None
    created_by: UUID
    created_at: datetime
    source_profile: str
    source_hash: str
    content_hash: str
    schema_version: str
    canonicalizer_version: str
    mapping: tuple[tuple[str, str], ...] = ()
    provenance: dict[str, JsonValue] = Field(default_factory=dict)
    validation: ReadinessReport | None = None


class RevisionDetail(Contract):
    metadata: RevisionMetadata
    source_document: str
    canonical_model: CanonicalModel
    library_snapshot: dict[str, JsonValue]


class RevisionPage(Contract):
    items: tuple[RevisionMetadata, ...]
    next_cursor: UUID | None


class RevisionComparison(Contract):
    left: RevisionMetadata
    right: RevisionMetadata
    same_content: bool
    same_source: bool


class Publication(Contract):
    revision: RevisionMetadata
    branch: Branch
    etag: str


class CreatedModel(Contract):
    model: StoredModel
    branch: Branch
    etag: str


class SavedDraft(Contract):
    draft: Draft
    etag: str
    validation: ReadinessReport


class SavedSnapshot(Contract):
    binding: CreatedModel
    revision: RevisionDetail
    reused: bool = False


class ProjectPage(Contract):
    items: tuple[Project, ...]
    next_offset: int | None
