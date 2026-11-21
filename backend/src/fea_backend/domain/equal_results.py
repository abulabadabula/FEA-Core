"""Offline Equal requests/results; production raw-result schemas remain unchanged."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import CompiledNode, CompileSettings, DofMap, Hash
from fea_backend.domain.equal import EqualReduction
from fea_backend.domain.models import CanonicalModel, Contract, Identifier, Positive, Scalar
from fea_backend.domain.numerics import NativeMemberResult, SparseMatrix
from fea_backend.domain.results import QualityReport


class EqualSolveRequest(Contract):
    model: CanonicalModel
    revision_id: UUID
    compiler: CompileSettings = CompileSettings(constraint_policy="equal_2d_offline")
    case_ids: Annotated[tuple[Identifier, ...] | None, Field(max_length=32)] = None
    member_stations: Annotated[int, Field(ge=2, le=101, strict=True)] = 5
    condition_limit: Annotated[float, Field(ge=1e4, le=1e12, allow_inf_nan=False)] = 1e12
    residual_tolerance: Annotated[float, Field(ge=1e-14, le=1e-8, allow_inf_nan=False)] = 1e-8


class EqualCaseResult(Contract):
    case_id: Identifier
    displacements: tuple[Scalar, ...]
    reduced_displacements: tuple[Scalar, ...]
    applied_loads: tuple[Scalar, ...]
    support_reactions: tuple[Scalar, ...]
    constraint_forces: tuple[Scalar, ...]
    equation_multipliers: tuple[Scalar, ...]


class EqualSolveResult(Contract):
    stage: Literal["offline_equal_raw"] = "offline_equal_raw"
    version: Literal["offline-equal-2d/1"] = "offline-equal-2d/1"
    implementation_hash: Hash
    request_hash: Hash
    revision_hash: Hash
    compiled_hash: Hash
    reduction: EqualReduction
    dof_map: DofMap
    nodes: tuple[CompiledNode, ...]
    stiffness: SparseMatrix
    reduced_stiffness: SparseMatrix | None
    cases: Annotated[tuple[EqualCaseResult, ...], Field(min_length=1, max_length=32)]
    members: tuple[NativeMemberResult, ...]
    condition_estimate: Positive
    condition_estimate_kind: Literal["scaled_one_norm_lower_estimate"] = (
        "scaled_one_norm_lower_estimate"
    )
    factorizations: Annotated[int, Field(ge=0, le=1, strict=True)]
    factorization_key: Hash
    force_convention: Literal["K_u_equals_f_plus_support_plus_C_transpose_lambda"] = (
        "K_u_equals_f_plus_support_plus_C_transpose_lambda"
    )
    quality_certified: Literal[False] = False
    publication_ready: Literal[False] = False

    @model_validator(mode="after")
    def shapes(self) -> Self:
        n, q, e = (
            len(self.dof_map.entries),
            len(self.reduction.representatives),
            len(self.reduction.equations),
        )
        if (
            self.stiffness.size != n
            or len(self.reduction.column_map) != n
            or (self.reduced_stiffness is None) != (q == 0)
            or self.reduced_stiffness is not None
            and self.reduced_stiffness.size != q
            or self.factorizations != (1 if q else 0)
            or len({c.case_id for c in self.cases}) != len(self.cases)
            or tuple(d.index for d in self.dof_map.entries) != tuple(range(n))
            or any(
                len(v) != n
                for c in self.cases
                for v in (
                    c.displacements,
                    c.applied_loads,
                    c.support_reactions,
                    c.constraint_forces,
                )
            )
            or any(
                len(c.reduced_displacements) != q or len(c.equation_multipliers) != e
                for c in self.cases
            )
        ):
            raise ValueError("Equal original/reduced/result dimensions differ")
        case_ids = tuple(c.case_id for c in self.cases)
        if len({m.entity_id for m in self.members}) != len(self.members):
            raise ValueError("Duplicate Equal member results")
        if sum(len(c.samples) for m in self.members for c in m.cases) > 100_000:
            raise ValueError("Equal member sample budget exceeded")
        for member in self.members:
            width = 6 if member.kind == "frame2d" else 4
            if (
                tuple(c.case_id for c in member.cases) != case_ids
                or len(member.original_stiffness) != width
                or any(len(row) != width for row in member.original_stiffness)
                or any(
                    len(v) != width
                    for c in member.cases
                    for v in (
                        c.local_displacements,
                        c.end_actions,
                        c.consistent_loads,
                        c.effective_loads,
                    )
                )
            ):
                raise ValueError("Equal member vectors or case mapping differ")
        return self


class EqualCheckResult(Contract):
    stage: Literal["offline_equal_check"] = "offline_equal_check"
    request_hash: Hash
    result_hash: Hash
    quality: QualityReport
    publication_ready: Literal[False] = False


class EqualExecutionRaw(Contract):
    """Frozen production identity around the unchanged uncertified numerical payload."""

    schema_version: Literal["fea-equal-execution/1.0"] = "fea-equal-execution/1.0"
    revision_id: UUID
    plan_id: UUID
    plan_hash: Hash
    engine: Literal["native-equal-2d"] = "native-equal-2d"
    engine_version: str
    adapter_version: str
    recovery_version: str
    result: EqualSolveResult
