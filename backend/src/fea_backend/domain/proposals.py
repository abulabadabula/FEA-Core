"""Finite model edits and immutable review data; never executable expressions or JSON paths."""

import json
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, Field, JsonValue, model_validator

from fea_backend.domain.models import (
    CanonicalModel,
    Contract,
    Frame2D,
    Frame3D,
    Identifier,
    Issue,
    Node,
    Positive,
    StaticCase,
    Support,
    Vector,
)
from fea_backend.domain.serialization import digest


class AddNode(Contract):
    op: Literal["AddNode"]
    node: Node


class AddFrame(Contract):
    op: Literal["AddFrame"]
    frame: Annotated[Frame2D | Frame3D, Field(discriminator="kind")]


class AssignSection(Contract):
    op: Literal["AssignSection"]
    element_id: Identifier
    expected_section_id: Identifier
    section_id: Identifier


class SetSupport(Contract):
    op: Literal["SetSupport"]
    node_id: Identifier
    expected: Support | None
    support: Support | None

    @model_validator(mode="after")
    def target(self) -> Self:
        if any(v is not None and v.node_id != self.node_id for v in (self.expected, self.support)):
            raise ValueError("Support target differs")
        return self


class CreateLoadCase(Contract):
    op: Literal["CreateLoadCase"]
    case: StaticCase


class MoveNode(Contract):
    op: Literal["MoveNode"]
    node_id: Identifier
    expected_coordinates: Vector
    coordinates: Vector


class RemoveNode(Contract):
    op: Literal["RemoveNode"]
    node_id: Identifier
    expected_coordinates: Vector


ModelCommand = Annotated[
    AddNode | AddFrame | AssignSection | SetSupport | CreateLoadCase | MoveNode | RemoveNode,
    Field(discriminator="op"),
]


class FrameTemplate(Contract):
    joint_policy: Literal["shared-node-rigid"]
    template_version: Literal["orthogonal-frame/1"] = "orthogonal-frame/1"
    dimension: Literal[2, 3]
    prefix: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,23}$")]
    length_unit: Literal["m", "mm"]
    spans_x: Annotated[tuple[Positive, ...], Field(min_length=1, max_length=20)]
    spans_y: Annotated[tuple[Positive, ...], Field(max_length=20)] = ()
    storey_heights: Annotated[tuple[Positive, ...], Field(min_length=1, max_length=20)]
    origin: Vector
    beam_section_id: Identifier
    column_section_id: Identifier
    parameter_source: Annotated[str, Field(min_length=1, max_length=200)]

    @model_validator(mode="after")
    def axes(self) -> Self:
        if bool(self.spans_y) != (self.dimension == 3):
            raise ValueError("3D requires explicit Y spans; 2D has no Y spans")
        if self.dimension == 2 and self.origin[2] != 0:
            raise ValueError("2D template requires Z=0")
        if (len(self.spans_x) + 1) * (len(self.spans_y) + 1) * (
            len(self.storey_heights) + 1
        ) > 10000:
            raise ValueError("Template node budget exceeded")
        return self


class ProposalRequest(Contract):
    base_revision_id: UUID
    expected_head_etag: Annotated[str, Field(min_length=1, max_length=150)]
    commands: Annotated[tuple[ModelCommand, ...], Field(max_length=1000)] = ()
    template: FrameTemplate | None = None
    restore_revision_id: UUID | None = None

    @model_validator(mode="after")
    def mode(self) -> Self:
        if self.restore_revision_id is not None:
            if self.commands or self.template is not None:
                raise ValueError("Revision restore cannot mix with edit commands")
        elif not self.commands and self.template is None:
            raise ValueError("At least one typed edit or template is required")
        return self


class EntityChange(Contract):
    domain: str
    entity_id: str
    before: JsonValue
    after: JsonValue


class ProposalContent(Contract):
    proposal_id: UUID
    tenant_id: UUID
    project_id: UUID
    model_id: UUID
    branch_id: UUID
    created_by: UUID
    created_at: AwareDatetime
    request: ProposalRequest
    base_content_hash: str
    candidate: CanonicalModel
    candidate_hash: str
    source_document: Annotated[str, Field(max_length=10485760)]
    source_profile: str
    diff: tuple[EntityChange, ...]
    protected_domains: tuple[str, ...]
    issues: tuple[Issue, ...]
    repair_commands: tuple[ModelCommand, ...] = ()
    validator_version: str
    analysis_ready: Literal[False] = False


class ModelProposal(ProposalContent):
    proposal_hash: str


def proposal_digest(value: ProposalContent) -> str:
    data = value.model_dump(mode="json", exclude={"proposal_hash"})
    return digest(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


class ModelCommandCapabilities(Contract):
    version: Literal["model-commands/1"] = "model-commands/1"
    commands: tuple[str, ...] = (
        "AddNode",
        "AddFrame",
        "AssignSection",
        "SetSupport",
        "CreateLoadCase",
        "MoveNode",
        "RemoveNode",
    )
    template_versions: tuple[str, ...] = ("orthogonal-frame/1",)
    dimensions: tuple[int, ...] = (2, 3)
    max_commands: Literal[1000] = 1000
    protected_edits_require: Literal["project:manage"] = "project:manage"
    revision_restore: Literal[True] = True
    automatic_engineering_fills: Literal[False] = False
    analysis_ready: Literal[False] = False
