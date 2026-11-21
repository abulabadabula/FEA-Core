"""Portable spatial-frame raw output. M11 owns cross-engine normalization/quality."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import CompiledNode, DofMap, Hash
from fea_backend.domain.models import Contract, Dof, Identifier, Positive, Scalar, Vector
from fea_backend.domain.numerics import SparseMatrix


class SpatialSample(Contract):
    station: Scalar  # distance from the source physical member's i end, m
    coordinates: Vector  # global, m
    local_translation: Vector  # public engine dx/dy/dz, m
    local_force: Vector  # signs identified by SpatialRawData.section_sign_convention
    local_moment: Vector


class SpatialMemberCase(Contract):
    case_id: Identifier
    # Joint DOFs transformed to member axes; released internal rotations are NOT joint DOFs.
    local_joint_displacements: Annotated[tuple[Scalar, ...], Field(min_length=12, max_length=12)]
    end_actions: Annotated[tuple[Scalar, ...], Field(min_length=12, max_length=12)]
    samples: tuple[SpatialSample, ...]


class SpatialSubmember(Contract):
    entity_id: Identifier
    analysis_id: Identifier
    engine_member_id: str
    engine_submember_id: str
    node_ids: tuple[Identifier, Identifier]
    station_start: Scalar
    station_end: Positive
    local_axes: tuple[Vector, Vector, Vector]
    releases_i: tuple[Dof, ...]
    releases_j: tuple[Dof, ...]
    cases: tuple[SpatialMemberCase, ...]


class SpatialCaseResult(Contract):
    case_id: Identifier
    displacements: tuple[Scalar, ...]
    applied_loads: tuple[Scalar, ...]  # consistent RHS P - FER
    reactions: tuple[Scalar, ...]  # K*d - (P - FER), including free residual
    free_residual_relative: Scalar


class SpatialRawData(Contract):
    schema_version: Literal["fea-pynite-raw/1.0", "fea-native3d-raw/1.0"] = "fea-pynite-raw/1.0"
    result_stage: Literal["raw"] = "raw"
    quality_certified: Literal[False] = False
    revision_id: UUID
    revision_hash: Hash
    plan_id: UUID
    plan_hash: Hash
    compiled_hash: Hash
    engine: Literal["pynite-3d", "native-3d"] = "pynite-3d"
    engine_version: str
    adapter_version: str
    recovery_version: str
    section_sign_convention: Literal["pynite-3.2.0-public", "native-positive-x-cut/1"] = (
        "pynite-3.2.0-public"
    )
    dof_map: DofMap
    nodes: tuple[CompiledNode, ...]
    stiffness: SparseMatrix
    cases: tuple[SpatialCaseResult, ...]
    submembers: tuple[SpatialSubmember, ...]

    @model_validator(mode="after")
    def consistent_mapping(self) -> Self:
        expected = (
            ("fea-native3d-raw/1.0", "native-positive-x-cut/1")
            if self.engine == "native-3d"
            else ("fea-pynite-raw/1.0", "pynite-3.2.0-public")
        )
        if (self.schema_version, self.section_sign_convention) != expected:
            raise ValueError("Spatial engine/schema/sign convention differs")
        size = self.stiffness.size
        if tuple(e.index for e in self.dof_map.entries) != tuple(range(size)):
            raise ValueError("Spatial DOF/matrix mapping differs")
        cases = tuple(c.case_id for c in self.cases)
        if (
            not cases
            or len(set(cases)) != len(cases)
            or any(
                len(v) != size
                for c in self.cases
                for v in (c.displacements, c.applied_loads, c.reactions)
            )
        ):
            raise ValueError("Spatial case mapping differs")
        nodes = {n.source_id for n in self.nodes}
        if len(nodes) != len(self.nodes) or any(
            e.node_id not in nodes for e in self.dof_map.entries
        ):
            raise ValueError("Spatial node/DOF mapping differs")
        if len({m.engine_submember_id for m in self.submembers}) != len(self.submembers):
            raise ValueError("Spatial child IDs must be unique")
        for member in self.submembers:
            if (
                any(n not in nodes for n in member.node_ids)
                or tuple(c.case_id for c in member.cases) != cases
                or member.station_end <= member.station_start
            ):
                raise ValueError("Spatial child mapping differs")
        return self
