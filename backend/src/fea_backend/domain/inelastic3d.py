"""Explicit local small-strain inelastic and time-history analysis contracts."""

from typing import Annotated, Literal, Self
import math

from pydantic import Field, model_validator

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.domain.models import Contract, DynamicFunction, Identifier, Positive, Scalar
from fea_backend.domain.unilateral import CanonicalAxialSettings

Nonnegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class AccelerationRecord(Contract):
    direction: Literal["UX", "UY", "UZ"]
    function: DynamicFunction
    scale_m_s2: Positive
    extrapolation: Literal["reject", "zero"]

    @model_validator(mode="after")
    def correct_function(self) -> Self:
        if self.function.kind != "time_history":
            raise ValueError("TIME_HISTORY_FUNCTION_REQUIRED")
        if len(self.function.points) > 10000:
            raise ValueError("TIME_HISTORY_FUNCTION_BUDGET")
        return self


class TimeGrid(Contract):
    dt: Positive
    steps: Annotated[int, Field(strict=True, ge=1, le=50000)]
    output_stride: Annotated[int, Field(strict=True, ge=1, le=50000)] = 1
    excitations: Annotated[tuple[AccelerationRecord, ...], Field(max_length=3)] = ()

    @model_validator(mode="after")
    def unique_directions(self) -> Self:
        if not math.isfinite(self.dt * self.steps):
            raise ValueError("TIME_HISTORY_GRID_NONFINITE")
        if len({e.direction for e in self.excitations}) != len(self.excitations):
            raise ValueError("TIME_HISTORY_DUPLICATE_DIRECTION")
        return self


class ModalHistorySettings(Contract):
    id: Identifier
    mass: MassDefinition
    modal: ModalSettings
    grid: TimeGrid
    damping: Annotated[float, Field(ge=0, lt=1, allow_inf_nan=False)]
    initial_coordinates: tuple[Scalar, ...] = ()
    initial_velocities: tuple[Scalar, ...] = ()
    minimum_mass_ratio: Annotated[float, Field(gt=0, le=1)] = 0.9
    insufficient_mass: Literal["warn", "reject"] = "reject"

    @model_validator(mode="after")
    def initial_dimensions(self) -> Self:
        if any(len(v) not in (0, self.modal.modes) for v in (
            self.initial_coordinates, self.initial_velocities,
        )):
            raise ValueError("HISTORY_INITIAL_DIMENSION")
        return self


class BilinearHinge(Contract):
    id: Identifier
    element_id: Identifier
    end: Literal["I", "J"]
    axis: Literal["RY", "RZ"]
    stiffness_nm_rad: Positive
    yield_moment_nm: Positive
    hardening_ratio: Annotated[float, Field(ge=0, lt=1, allow_inf_nan=False)]


class J2Layer(Contract):
    thickness: Positive
    E: Positive
    nu: Annotated[float, Field(gt=-1, lt=0.49, allow_inf_nan=False)]
    yield_stress: Positive
    hardening_pa: Nonnegative
    points: Literal[2, 3] = 3


class LayeredShell(Contract):
    element_id: Identifier
    layers: Annotated[tuple[J2Layer, ...], Field(min_length=1, max_length=32)]


class InelasticModel(Contract):
    hinges: Annotated[tuple[BilinearHinge, ...], Field(max_length=256)] = ()
    shells: Annotated[tuple[LayeredShell, ...], Field(max_length=256)] = ()
    max_dofs: Annotated[int, Field(strict=True, ge=1, le=600)] = 300

    @model_validator(mode="after")
    def unique_assignments(self) -> Self:
        if len({h.id for h in self.hinges}) != len(self.hinges) or len(
            {(h.element_id, h.end, h.axis) for h in self.hinges}
        ) != len(self.hinges):
            raise ValueError("HINGE_DUPLICATE")
        if len({s.element_id for s in self.shells}) != len(self.shells):
            raise ValueError("LAYERED_SHELL_DUPLICATE")
        return self


class NewtonSettings(Contract):
    max_iterations: Annotated[int, Field(strict=True, ge=2, le=100)] = 30
    force_tolerance: Annotated[float, Field(ge=1e-12, le=1e-5)] = 1e-8
    displacement_tolerance: Annotated[float, Field(ge=1e-12, le=1e-5)] = 1e-9


class StaticPathSettings(Contract):
    id: Identifier
    constitutive: InelasticModel
    case_id: Identifier
    control: Literal["load", "displacement"]
    targets: Annotated[tuple[Scalar, ...], Field(min_length=1, max_length=2000)]
    control_node: Identifier | None = None
    control_dof: Literal["UX", "UY", "UZ"] | None = None
    preload_case_id: Identifier | None = None
    preload_steps: Annotated[int, Field(strict=True, ge=1, le=100)] = 5
    newton: NewtonSettings = NewtonSettings()
    line_search_reductions: Annotated[int, Field(strict=True, ge=1, le=12)] = Field(
        default=8, exclude_if=lambda v: v == 8
    )

    @model_validator(mode="after")
    def control_reference(self) -> Self:
        if (self.control == "displacement") != (
            self.control_node is not None and self.control_dof is not None
        ):
            raise ValueError("PUSHOVER_CONTROL_REFERENCE_REQUIRED")
        if self.control == "load" and (
            self.control_node is not None or self.control_dof is not None
        ):
            raise ValueError("UNUSED_CONTROL_REFERENCE")
        return self


class DirectHistorySettings(Contract):
    id: Identifier
    constitutive: InelasticModel
    mass: MassDefinition
    grid: TimeGrid
    damping_mass_per_s: Nonnegative = 0.0
    newton: NewtonSettings = NewtonSettings()


class InelasticRequest(Contract):
    unilateral_statics: Annotated[tuple[CanonicalAxialSettings, ...], Field(max_length=16)] = Field(
        default=(), exclude_if=lambda v: not v
    )
    modal_histories: Annotated[tuple[ModalHistorySettings, ...], Field(max_length=16)] = ()
    static_paths: Annotated[tuple[StaticPathSettings, ...], Field(max_length=16)] = ()
    direct_histories: Annotated[tuple[DirectHistorySettings, ...], Field(max_length=16)] = ()

    @model_validator(mode="after")
    def nonempty_unique(self) -> Self:
        cases = self.modal_histories + self.static_paths + self.direct_histories + self.unilateral_statics
        if not cases or len({c.id for c in cases}) != len(cases):
            raise ValueError("INELASTIC_CASE_IDS_EMPTY_OR_DUPLICATED")
        return self
