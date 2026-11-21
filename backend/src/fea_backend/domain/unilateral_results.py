"""Frozen axial-only states retain original source DOFs and explicit member identities."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.models import Contract, Dof, Identifier, Scalar
from fea_backend.domain.unilateral import CanonicalAxialSettings


class AxialIteration(Contract):
    iteration: Annotated[int, Field(strict=True, ge=0, le=99)]
    active: Annotated[tuple[Annotated[bool, Field(strict=True)], ...], Field(max_length=1000)]
    trial_active: Annotated[tuple[Annotated[bool, Field(strict=True)], ...], Field(max_length=1000)]
    residual_n: Annotated[float, Field(ge=0, allow_inf_nan=False)]


class AxialMemberState(Contract):
    element_id: Identifier
    behavior: Literal["bilateral", "tension_only", "compression_only"]
    active: bool
    extension_m: Scalar
    axial_force_n: Scalar


class CanonicalAxialCaseResult(Contract):
    case_id: Identifier
    displacements: Annotated[tuple[Scalar, ...], Field(max_length=1200)]
    support_actions: Annotated[tuple[Scalar, ...], Field(max_length=1200)]
    members: Annotated[tuple[AxialMemberState, ...], Field(max_length=1000)]
    history: Annotated[tuple[AxialIteration, ...], Field(min_length=1, max_length=100)]


class CanonicalAxialQuality(Contract):
    version: Literal["native-unilateral-quality/1"] = "native-unilateral-quality/1"
    status: Literal["passed"] = "passed"
    basis: Literal["axial_compatibility_nodal_equilibrium_and_active_tangent"] = "axial_compatibility_nodal_equilibrium_and_active_tangent"
    case_residuals_n: Annotated[tuple[Scalar, ...], Field(min_length=1, max_length=32)]


class CanonicalAxialReceipt(Contract):
    version: Literal["fea-canonical-axial-result/1"] = "fea-canonical-axial-result/1"
    analysis: Literal["unilateral_axial"] = "unilateral_axial"
    revision_id: UUID
    compiled_hash: Hash
    dependency_hash: Hash
    axial_input_hash: Hash
    runtime_source_hash: Hash
    settings: CanonicalAxialSettings
    dof_keys: Annotated[tuple[tuple[Identifier, Dof], ...], Field(min_length=1, max_length=1200)]
    member_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=1000)]
    results: Annotated[tuple[CanonicalAxialCaseResult, ...], Field(min_length=1, max_length=32)]
    quality: CanonicalAxialQuality

    @model_validator(mode="after")
    def bound_states(self) -> Self:
        behaviors = {a.element_id: a.behavior for a in self.settings.assignments}
        if (tuple(r.case_id for r in self.results) != self.settings.case_ids
                or len(set(self.dof_keys)) != len(self.dof_keys)
                or len(set(self.member_ids)) != len(self.member_ids)
                or set(self.member_ids) != {a.element_id for a in self.settings.assignments}
                or len(self.quality.case_residuals_n) != len(self.results)
                or any(r < 0 or r > self.settings.force_tolerance_n for r in self.quality.case_residuals_n)
                or any(len(r.displacements) != len(self.dof_keys) or len(r.support_actions) != len(self.dof_keys)
                    or tuple(m.element_id for m in r.members) != self.member_ids
                    or len(r.history) > self.settings.max_iterations
                    or any(len(h.active) != len(self.member_ids) or len(h.trial_active) != len(self.member_ids)
                           for h in r.history) for r in self.results)
                or any(m.behavior != behaviors[m.element_id] for r in self.results for m in r.members)
                or any(tuple(m.active for m in r.members) != r.history[-1].active
                       or r.history[-1].active != r.history[-1].trial_active for r in self.results)
                or any(dof.startswith("R") and (r.displacements[i] != 0 or r.support_actions[i] != 0)
                       for r in self.results for i, (_, dof) in enumerate(self.dof_keys))):
            raise ValueError("UNILATERAL_RECEIPT_BINDING_INVALID")
        return self
