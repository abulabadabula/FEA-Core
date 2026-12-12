"""Immutable, versioned snapshots of project calculator inputs."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, JsonValue, StringConstraints

from fea_backend.domain.models import Contract

ToolId = Literal[
    "section-properties",
    "beam-fea",
    "fin-plate-connection",
    "beam-splice-connection",
    "portal-frame",
    "seismic-distribution",
    "plywood-shear-wall",
    "timber-screw-connection",
    "concrete-beam",
    "concrete-column",
    "differential-settlement",
    "raft-slab",
    "nzs1170-loads",
    "timber-beam",
    "timber-pole-wall",
    "pad-footing",
]
TargetKind = Literal["component", "substructure", "project"]
Target = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class ToolCheckInput(Contract):
    tool_id: ToolId
    target_kind: TargetKind
    target_reference: Target
    input_version: Literal[1]
    inputs: dict[str, JsonValue] = Field(min_length=1)


class ToolCheckSummary(Contract):
    number: int
    tool_id: ToolId
    target_kind: TargetKind
    target_reference: str
    created_by: UUID
    created_at: datetime


class ToolCheck(ToolCheckSummary):
    project_id: UUID
    input_version: Literal[1]
    inputs: dict[str, JsonValue]


class ToolCheckPage(Contract):
    project_id: UUID
    project_name: str
    can_create: bool
    items: tuple[ToolCheckSummary, ...]
    next_before: int | None
