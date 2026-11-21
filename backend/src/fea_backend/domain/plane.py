"""Offline M20 inputs and unsmoothed integration-point results, in SI units."""

import json
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import CompiledNode, CompileSettings, DofMap, Hash
from fea_backend.domain.models import CanonicalModel, Contract, Identifier, Positive, Scalar, Vector
from fea_backend.domain.numerics import NativeCaseResult, NativeMemberResult, SparseMatrix
from fea_backend.domain.results import QualityPolicy, QualityReport
from fea_backend.domain.serialization import digest


class EdgeTraction(Contract):
    id: Identifier
    kind: Literal["edge_traction"] = "edge_traction"
    pattern_id: Identifier
    element_id: Identifier
    edge: Annotated[int, Field(ge=0, le=3, strict=True)]
    coordinate_system: Literal["global"] = "global"
    traction: tuple[Scalar, Scalar]  # Pa; edge i runs node i -> node (i+1)%n


class PlaneSolveRequest(Contract):
    model: CanonicalModel
    revision_id: UUID
    compiler: CompileSettings = CompileSettings()
    case_ids: Annotated[tuple[Identifier, ...] | None, Field(max_length=32)] = None
    edge_tractions: Annotated[tuple[EdgeTraction, ...], Field(max_length=50_000)] = ()
    member_stations: int = Field(
        default=11, ge=2, le=101, strict=True, exclude_if=lambda v: v == 11
    )


def plane_request_hash(request: PlaneSolveRequest) -> str:
    return digest(
        json.dumps(
            request.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    )


class PlaneIntegrationPoint(Contract):
    natural_coordinates: tuple[Scalar, Scalar]
    coordinates: Vector
    integration_measure: Positive  # t * det(J) * quadrature weight, m^3
    strain: tuple[Scalar, Scalar, Scalar]  # exx, eyy, engineering gamma_xy
    stress: tuple[Scalar, Scalar, Scalar]  # sigma_xx, sigma_yy, tau_xy, Pa
    epsilon_zz: Scalar
    sigma_zz: Scalar


class PlaneElementResult(Contract):
    entity_id: Identifier
    case_id: Identifier
    topology: Literal["plane3", "plane4"]
    formulation: Literal["plane-stress", "plane-strain"]
    basis: Literal["raw_integration_points_global_XY"] = "raw_integration_points_global_XY"
    smoothed: Literal[False] = False
    points: tuple[PlaneIntegrationPoint, ...]


class PlaneSystemData(Contract):
    schema_version: Literal["fea-plane-system/1.0"] = "fea-plane-system/1.0"
    context_kind: Literal["offline_request"] = "offline_request"
    numpy_version: Literal["2.5.4"] = "2.5.4"
    scipy_version: Literal["1.18.1"] = "1.18.1"
    nodes: tuple[CompiledNode, ...]
    stiffness: SparseMatrix


class PlaneSolveResult(Contract):
    stage: Literal["offline_plane_raw"] = "offline_plane_raw"
    implementation_version: Literal["native-plane/1"] = "native-plane/1"
    implementation_hash: Hash
    request_hash: Hash
    revision_hash: Hash
    compiled_hash: Hash
    dof_map: DofMap
    cases: tuple[NativeCaseResult, ...]
    plane_elements: tuple[PlaneElementResult, ...]
    condition_estimate: Positive
    factorizations: Annotated[int, Field(ge=0, le=1, strict=True)]
    warnings: tuple[str, ...]
    quality_certified: Literal[False] = False
    publication_ready: Literal[False] = False
    system: PlaneSystemData | None = Field(default=None, exclude_if=lambda value: value is None)
    members: tuple[NativeMemberResult, ...] = Field(
        default=(), max_length=50_000, exclude_if=lambda v: not v
    )

    @model_validator(mode="after")
    def portable_mapping(self) -> Self:
        n = len(self.dof_map.entries)
        ids = tuple(c.case_id for c in self.cases)
        keys = {(p.entity_id, p.case_id) for p in self.plane_elements}
        if (
            not 0 < n <= 50_000
            or not ids
            or len(ids) > 32
            or len(set(ids)) != len(ids)
            or tuple(d.index for d in self.dof_map.entries) != tuple(range(n))
            or any(
                len(v) != n
                for c in self.cases
                for v in (c.displacements, c.applied_loads, c.reactions)
            )
            or len(keys) != len(self.plane_elements)
            or any(
                p.case_id not in ids or len(p.points) != (1 if p.topology == "plane3" else 4)
                for p in self.plane_elements
            )
        ):
            raise ValueError("Plane result DOF/case/integration-point mapping is inconsistent")
        if (
            len({m.entity_id for m in self.members}) != len(self.members)
            or sum(len(c.samples) for m in self.members for c in m.cases) > 100_000
        ):
            raise ValueError("Mixed member IDs or sample budget is inconsistent")
        for member in self.members:
            size = 6 if member.kind == "frame2d" else 4
            if (
                tuple(c.case_id for c in member.cases) != ids
                or len(member.original_stiffness) != size
                or any(len(row) != size for row in member.original_stiffness)
                or any(
                    len(v) != size
                    for c in member.cases
                    for v in (
                        c.local_displacements,
                        c.end_actions,
                        c.consistent_loads,
                        c.effective_loads,
                    )
                )
            ):
                raise ValueError("Mixed member case/stiffness/vector mapping is inconsistent")
        if self.system is not None:
            nodes = self.system.nodes
            node_ids = {node.source_id for node in nodes}
            by_node: dict[str, list[int]] = {}
            for entry in self.dof_map.entries:
                by_node.setdefault(entry.node_id, []).append(entry.index)
            if (
                self.system.stiffness.size != n
                or len(node_ids) != len(nodes)
                or tuple(node.solver_index for node in nodes) != tuple(range(len(nodes)))
                or any(d.node_id not in node_ids for d in self.dof_map.entries)
                or any(node.dof_indices != tuple(by_node.get(node.source_id, ())) for node in nodes)
            ):
                raise ValueError("Portable plane node/matrix mapping is inconsistent")
        return self


class PlaneCheckSettings(Contract):
    policy: QualityPolicy = QualityPolicy()
    stress_absolute: Annotated[float, Field(gt=0, le=1e-3)] = 1e-4  # Pa
    strain_absolute: Annotated[float, Field(gt=0, le=1e-10)] = 1e-12
    allow_mixed: bool = Field(default=False, strict=True, exclude_if=lambda v: not v)


class PlaneExecutionRaw(Contract):
    """Frozen production identity around an unchanged portable mathematical payload."""

    schema_version: Literal["fea-plane-execution/1.0"] = "fea-plane-execution/1.0"
    revision_id: UUID
    plan_id: UUID
    plan_hash: Hash
    engine: Literal["native-plane-2d"] = "native-plane-2d"
    engine_version: str
    adapter_version: str
    recovery_version: str
    result: PlaneSolveResult


class PlaneCheckResult(Contract):
    stage: Literal["offline_plane_check"] = "offline_plane_check"
    checker_version: Literal["plane-quality/1"] = "plane-quality/1"
    checker_implementation_hash: Hash
    declared_solver_implementation_hash: Hash
    result_checksum: Hash
    request_hash: Hash
    revision_hash: Hash
    compiled_hash: Hash
    settings: PlaneCheckSettings
    quality: QualityReport
    publication_ready: Literal[False] = False

    @model_validator(mode="after")
    def policy_matches(self) -> Self:
        if self.quality.policy != self.settings.policy:
            raise ValueError("Plane quality policy differs from declared settings")
        return self
