"""Portable raw MITC4 shell data. No solver or numerical-library dependencies."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import CompiledNode, DofMap, Hash
from fea_backend.domain.models import Contract, Identifier, Positive, Scalar, Vector
from fea_backend.domain.numerics import SparseMatrix
from fea_backend.domain.spatial_connections import SpatialConstraintCase, SpatialReduction
from fea_backend.domain.spatial_results import SpatialCaseResult, SpatialSubmember

SurfaceLocalVector = Annotated[tuple[Scalar, ...], Field(min_length=18, max_length=24)]


class ShellPoint(Contract):
    point_index: Annotated[int, Field(ge=0, le=8)]
    natural_coordinates: tuple[Scalar, Scalar]
    coordinates: Vector
    integration_measure: Positive
    membrane_strain: Vector
    curvature: Vector
    shear_strain: tuple[Scalar, Scalar]
    membrane_force: Vector  # N/m
    bending_moment: Vector  # N*m/m
    shear_force: tuple[Scalar, Scalar]  # N/m
    top_stress: Vector  # Pa, z=+t/2 along the ordered local normal
    bottom_stress: Vector


class ShellCaseResult(Contract):
    case_id: Identifier
    local_displacements: SurfaceLocalVector
    end_actions: SurfaceLocalVector
    points: Annotated[tuple[ShellPoint, ...], Field(min_length=1, max_length=9)]


class ShellMemberResult(Contract):
    formulation: Literal[
        "mindlin_mitc4", "q4_membrane", "cst_membrane", "kirchhoff_adini", "q4_adini"
    ] = Field(default="mindlin_mitc4", exclude_if=lambda v: v == "mindlin_mitc4")
    entity_id: Identifier
    analysis_id: Identifier
    node_ids: Annotated[tuple[Identifier, ...], Field(min_length=3, max_length=4)]
    local_axes: tuple[Vector, Vector, Vector]
    cases: tuple[ShellCaseResult, ...]

    @model_validator(mode="after")
    def topology_matches(self) -> Self:
        nodes = len(self.node_ids)
        if (nodes == 3) != (self.formulation == "cst_membrane") or len(set(self.node_ids)) != nodes:
            raise ValueError("Surface node count/formulation differs")
        points = (
            1 if nodes == 3 else (9 if self.formulation in {"kirchhoff_adini", "q4_adini"} else 4)
        )
        if any(
            len(c.local_displacements) != 6 * nodes
            or len(c.end_actions) != 6 * nodes
            or tuple(p.point_index for p in c.points) != tuple(range(points))
            for c in self.cases
        ):
            raise ValueError("Surface vector/point count differs from topology")
        return self


class ShellRawData(Contract):
    schema_version: Literal["fea-shell-execution/1.0", "fea-connected3d-raw/1.0"] = (
        "fea-shell-execution/1.0"
    )
    engine: Literal["native-shell-3d", "native-connected-3d"] = "native-shell-3d"
    spatial_reduction: SpatialReduction | None = Field(default=None, exclude_if=lambda v: v is None)
    connection_cases: tuple[SpatialConstraintCase, ...] = Field(
        default=(), exclude_if=lambda v: not v
    )
    result_stage: Literal["raw"] = "raw"
    quality_certified: Literal[False] = False
    revision_id: UUID
    revision_hash: Hash
    plan_id: UUID
    plan_hash: Hash
    compiled_hash: Hash
    engine_version: str
    adapter_version: str
    recovery_version: str
    dof_map: DofMap
    nodes: tuple[CompiledNode, ...]
    stiffness: SparseMatrix
    cases: tuple[SpatialCaseResult, ...]
    shells: tuple[ShellMemberResult, ...]
    submembers: tuple[SpatialSubmember, ...] = ()
    condition_estimate: Scalar
    factorizations: Annotated[int, Field(ge=0, le=1)]

    @model_validator(mode="after")
    def consistent(self) -> Self:
        size = self.stiffness.size
        connected = self.engine == "native-connected-3d"
        if connected != (self.schema_version == "fea-connected3d-raw/1.0") or connected != (
            self.spatial_reduction is not None
        ):
            raise ValueError("Spatial engine/schema/reduction binding differs")
        if tuple(e.index for e in self.dof_map.entries) != tuple(range(size)):
            raise ValueError("Shell DOF/matrix mapping differs")
        ids = tuple(c.case_id for c in self.cases)
        if connected:
            assert self.spatial_reduction is not None
            if (
                len(self.spatial_reduction.rows) != size
                or tuple(c.case_id for c in self.connection_cases) != ids
                or any(
                    len(c.support_reactions) != size
                    or len(c.constraint_actions) != size
                    or len(c.multipliers) != len(self.spatial_reduction.equations)
                    for c in self.connection_cases
                )
            ):
                raise ValueError("Spatial action/reduction dimensions differ")
        elif self.connection_cases:
            raise ValueError("Legacy shell data cannot carry spatial actions")
        if (
            not ids
            or len(set(ids)) != len(ids)
            or any(
                len(v) != size
                for c in self.cases
                for v in (c.displacements, c.applied_loads, c.reactions)
            )
        ):
            raise ValueError("Shell case mapping differs")
        if len({s.entity_id for s in self.shells}) != len(self.shells):
            raise ValueError("Duplicate shell IDs")
        nodes = {n.source_id for n in self.nodes}
        if len(nodes) != len(self.nodes) or any(
            e.node_id not in nodes for e in self.dof_map.entries
        ):
            raise ValueError("Shell node/DOF mapping differs")
        if len({m.engine_submember_id for m in self.submembers}) != len(self.submembers):
            raise ValueError("Duplicate beam child IDs")
        all_members: tuple[ShellMemberResult | SpatialSubmember, ...] = (
            *self.shells,
            *self.submembers,
        )
        if any(n not in nodes for m in all_members for n in m.node_ids):
            raise ValueError("Unknown shell/beam node")
        for shell in self.shells:
            if tuple(c.case_id for c in shell.cases) != ids or any(
                tuple(p.point_index for p in c.points)
                != tuple(
                    range(
                        1
                        if shell.formulation == "cst_membrane"
                        else (9 if shell.formulation in {"kirchhoff_adini", "q4_adini"} else 4)
                    )
                )
                for c in shell.cases
            ):
                raise ValueError("Shell integration-point mapping differs")
        if any(tuple(c.case_id for c in m.cases) != ids for m in self.submembers):
            raise ValueError("Beam case mapping differs")
        return self
