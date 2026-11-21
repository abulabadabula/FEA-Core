"""Storage-facing DTOs; no ORM or database connection dependencies."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, JsonValue

from fea_backend.domain.models import Contract


class Project(Contract):
    project_id: UUID
    tenant_id: UUID
    name: str = Field(min_length=1, max_length=200)
    created_by: UUID
    created_at: datetime


class StoredModel(Contract):
    model_id: UUID
    project_id: UUID
    dimension: Literal[2, 3]
    name: str


class Branch(Contract):
    branch_id: UUID
    model_id: UUID
    name: str
    head_revision_id: UUID | None
    version: int = Field(ge=0)


class Draft(Contract):
    draft_id: UUID
    model_id: UUID
    branch_id: UUID
    source_json: dict[str, JsonValue]
    version: int = Field(ge=0)
    source_profile: str | None = None
    source_bytes: bytes | None = None
    base_revision_id: UUID | None = None
