"""Portable float64 native raw data. No SciPy objects and no quality certification."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import CompiledNode, DofMap, Hash
from fea_backend.domain.models import Contract, Dof, Identifier, Positive, Scalar, Vector


class SparseMatrix(Contract):
    format: Literal["csr"] = "csr"
    size: Annotated[int, Field(ge=1)]
    indptr: tuple[int, ...]
    indices: tuple[int, ...]
    data: tuple[Scalar, ...]

    @model_validator(mode="after")
    def csr_consistency(self) -> Self:
        if (
            len(self.indptr) != self.size + 1
            or self.indptr[0] != 0
            or self.indptr[-1] != len(self.data)
            or len(self.indices) != len(self.data)
            or any(a > b for a, b in zip(self.indptr, self.indptr[1:], strict=False))
            or any(not 0 <= i < self.size for i in self.indices)
        ):
            raise ValueError("Invalid CSR structure")
        return self


class NumericalMeasurements(Contract):
    free_residual: Scalar
    equilibrium: tuple[Scalar, Scalar, Scalar]
    equilibrium_relative: Scalar
    energy_basis: Literal["condensed_nodal"] = "condensed_nodal"
    discrete_strain_energy: Scalar
    load_work: Scalar
    prescribed_work: Scalar
    energy_relative: Scalar
    quality_certified: Literal[False] = False


class NativeCaseResult(Contract):
    case_id: Identifier
    displacements: tuple[Scalar, ...]
    applied_loads: tuple[Scalar, ...]
    reactions: tuple[Scalar, ...]
    measurements: NumericalMeasurements


class MemberSample(Contract):
    x: Scalar
    axial_force: Scalar
    shear_force: Scalar
    bending_moment: Scalar
    axial_displacement: Scalar
    transverse_displacement: Scalar


class NativeMemberCase(Contract):
    case_id: Identifier
    local_displacements: tuple[Scalar, ...]
    end_actions: tuple[Scalar, ...]
    consistent_loads: tuple[Scalar, ...]
    effective_loads: tuple[Scalar, ...]
    distributed: tuple[Scalar, Scalar]
    samples: tuple[MemberSample, ...]


class NativeMemberResult(Contract):
    entity_id: Identifier
    analysis_id: Identifier
    kind: Literal["frame2d", "truss2d"]
    node_ids: tuple[Identifier, Identifier]
    length: Positive
    axial_rigidity: Positive
    bending_rigidity: Positive | None
    local_axes: tuple[Vector, Vector, Vector]
    releases_i: tuple[Dof, ...]
    releases_j: tuple[Dof, ...]
    original_stiffness: tuple[tuple[Scalar, ...], ...]
    cases: tuple[NativeMemberCase, ...]


class NativeRawData(Contract):
    schema_version: Literal["fea-native-raw/1.0"] = "fea-native-raw/1.0"
    result_stage: Literal["raw"] = "raw"
    quality_certified: Literal[False] = False
    revision_id: UUID
    plan_id: UUID
    revision_hash: Hash
    plan_hash: Hash
    compiled_hash: Hash
    engine: str
    engine_version: str
    adapter_version: str
    recovery_version: str
    dof_map: DofMap
    nodes: tuple[CompiledNode, ...]
    stiffness: SparseMatrix
    cases: tuple[NativeCaseResult, ...]
    members: tuple[NativeMemberResult, ...]
    condition_estimate: Scalar
    condition_estimate_kind: Literal["scaled_one_norm_lower_estimate"] = (
        "scaled_one_norm_lower_estimate"
    )
    factorization_key: Hash
    factorizations: int

    @model_validator(mode="after")
    def consistent_raw_mapping(self) -> Self:
        n = self.stiffness.size
        if len(self.dof_map.entries) != n or tuple(d.index for d in self.dof_map.entries) != tuple(
            range(n)
        ):
            raise ValueError("Raw DOF/matrix sizes differ")
        case_ids = tuple(c.case_id for c in self.cases)
        if not case_ids or len(set(case_ids)) != len(case_ids):
            raise ValueError("Raw cases must be present and unique")
        if any(
            len(v) != n for c in self.cases for v in (c.displacements, c.applied_loads, c.reactions)
        ):
            raise ValueError("Raw case vector size differs from DOF map")
        node_ids = {node.source_id for node in self.nodes}
        if len(node_ids) != len(self.nodes) or any(
            d.node_id not in node_ids for d in self.dof_map.entries
        ):
            raise ValueError("Raw node/DOF mapping differs")
        if len({m.entity_id for m in self.members}) != len(self.members):
            raise ValueError("Raw member IDs must be unique")
        for member in self.members:
            size = 6 if member.kind == "frame2d" else 4
            if (
                any(key not in node_ids for key in member.node_ids)
                or tuple(c.case_id for c in member.cases) != case_ids
                or any(
                    len(vector) != size
                    for c in member.cases
                    for vector in (
                        c.local_displacements,
                        c.end_actions,
                        c.consistent_loads,
                        c.effective_loads,
                    )
                )
                or len(member.original_stiffness) != size
                or any(len(row) != size for row in member.original_stiffness)
            ):
                raise ValueError("Raw member mapping or case size differs")
        return self
