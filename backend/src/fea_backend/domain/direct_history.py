"""Typed fixed-geometry direct dynamics; production layer dynamics remains qualification-gated."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.inelastic3d import DirectHistorySettings
from fea_backend.domain.material_static import HingeObservation, HingeParameterSource
from fea_backend.domain.models import Contract, Dof, Identifier, Scalar

Vector = Annotated[tuple[Scalar, ...], Field(max_length=6000)]
Steps = Annotated[tuple[Annotated[int, Field(strict=True, ge=0, le=50000)], ...], Field(max_length=6000)]


class DirectHistoryDefinition(Contract):
    material_policy: Literal["fixed_geometry_bilinear_hinge_dynamics"]
    settings: DirectHistorySettings
    hinge_sources: Annotated[tuple[HingeParameterSource, ...], Field(max_length=256)]
    initial_state: Literal["zero_displacement_zero_velocity_unstrained"]
    line_search: Literal["armijo_20_halvings_fixed_time_step"]

    @model_validator(mode="after")
    def production_subset(self) -> Self:
        if self.settings.constitutive.shells:
            raise ValueError("DIRECT_LAYER_DYNAMICS_REQUIRES_R19_QUALIFICATION")
        if (len({s.hinge_id for s in self.hinge_sources}) != len(self.hinge_sources)
                or {s.hinge_id for s in self.hinge_sources} != {h.id for h in self.settings.constitutive.hinges}
                or self.settings.grid.steps * self.settings.newton.max_iterations > 100000):
            raise ValueError("DIRECT_HISTORY_SOURCE_COVERAGE_OR_ITERATION_BUDGET")
        return self


class DirectHistorySample(Contract):
    step: Annotated[int, Field(strict=True, ge=0, le=50000)]
    time: Annotated[Scalar, Field(ge=0)]
    displacements: Vector
    velocities: Vector
    relative_accelerations: Vector
    absolute_accelerations: Vector
    constitutive: Annotated[tuple[HingeObservation, ...], Field(max_length=256)]
    support_actions: Vector
    constraint_actions: Vector
    base_wrench_global_origin: tuple[Scalar, Scalar, Scalar, Scalar, Scalar, Scalar]


class DirectExtrema(Contract):
    minima: Vector
    maxima: Vector
    minimum_internal_steps: Steps
    maximum_internal_steps: Steps
    minimum_internal_times: Vector
    maximum_internal_times: Vector


class DirectDerivativeExtrema(Contract):
    velocities: DirectExtrema
    relative_accelerations: DirectExtrema
    absolute_accelerations: DirectExtrema


class DirectHistoryRaw(Contract):
    id: Identifier
    analysis: Literal["nonlinear_direct_time_history"]
    integrator: Literal["newmark_average_acceleration/1"]
    kinematics: Literal["small_strain_fixed_geometry"]
    dependency_hash: Hash
    settings: DirectHistorySettings
    samples: Annotated[tuple[DirectHistorySample, ...], Field(min_length=2, max_length=50001)]
    max_residual: Annotated[Scalar, Field(ge=0)]
    step_iterations: Annotated[tuple[Annotated[int, Field(strict=True, ge=1, le=100)], ...], Field(max_length=50000)]
    internal_step_extrema: DirectDerivativeExtrema
    displacement_extrema: DirectExtrema

    @model_validator(mode="after")
    def schedule(self) -> Self:
        grid = self.settings.grid
        indices = list(range(0, grid.steps + 1, grid.output_stride))
        if indices[-1] != grid.steps:
            indices.append(grid.steps)
        if (self.id != self.settings.id or len(self.step_iterations) != grid.steps
                or len(self.samples) != len(indices)
                or any(s.step != i or s.time != i * grid.dt for s, i in zip(self.samples, indices, strict=True))
                or self.max_residual > self.settings.newton.force_tolerance
                or any(v > self.settings.newton.max_iterations for v in self.step_iterations)):
            raise ValueError("DIRECT_HISTORY_SCHEDULE_INVALID")
        return self


class DirectHistoryQuality(Contract):
    version: Literal["native-direct-history-quality/1"] = "native-direct-history-quality/1"
    status: Literal["passed"] = "passed"
    basis: Literal["streaming_committed_state_newmark_dynamic_equilibrium"] = "streaming_committed_state_newmark_dynamic_equilibrium"
    committed_steps: Annotated[int, Field(strict=True, ge=2, le=50001)]
    maximum_dynamic_residual: Annotated[Scalar, Field(ge=0)]


class DirectHistoryReceipt(Contract):
    version: Literal["fea-direct-history-receipt/1"] = "fea-direct-history-receipt/1"
    revision_id: UUID
    compiled_hash: Hash
    runtime_source_hash: Hash
    dof_keys: Annotated[tuple[tuple[Identifier, Dof], ...], Field(min_length=1, max_length=6000)]
    raw: DirectHistoryRaw
    quality: DirectHistoryQuality

    @model_validator(mode="after")
    def dimensions(self) -> Self:
        n = len(self.dof_keys)
        if (len(set(self.dof_keys)) != n or self.quality.committed_steps != self.raw.settings.grid.steps + 1
                or self.quality.maximum_dynamic_residual > self.raw.settings.newton.force_tolerance
                or any(len(getattr(s, k)) != n for s in self.raw.samples for k in (
                    "displacements", "velocities", "relative_accelerations", "absolute_accelerations", "support_actions", "constraint_actions"))):
            raise ValueError("DIRECT_HISTORY_RECEIPT_DIMENSIONS")
        for extrema in (self.raw.displacement_extrema, self.raw.internal_step_extrema.velocities,
                        self.raw.internal_step_extrema.relative_accelerations, self.raw.internal_step_extrema.absolute_accelerations):
            if any(len(getattr(extrema, field)) != n for field in type(extrema).model_fields):
                raise ValueError("DIRECT_HISTORY_EXTREMA_DIMENSIONS")
            if any(lo > hi for lo, hi in zip(extrema.minima, extrema.maxima, strict=True)):
                raise ValueError("DIRECT_HISTORY_EXTREMA_ORDER")
            for steps, times in ((extrema.minimum_internal_steps, extrema.minimum_internal_times),
                                 (extrema.maximum_internal_steps, extrema.maximum_internal_times)):
                if any(step > self.raw.settings.grid.steps or time != step * self.raw.settings.grid.dt
                       for step, time in zip(steps, times, strict=True)):
                    raise ValueError("DIRECT_HISTORY_EXTREMA_TIME")
        return self
