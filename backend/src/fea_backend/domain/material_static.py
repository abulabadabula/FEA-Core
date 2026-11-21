"""Typed fixed-geometry material paths; engineering hinge parameters require explicit sources."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.inelastic3d import StaticPathSettings
from fea_backend.domain.models import Contract, Dof, Identifier, Scalar


class HingeParameterSource(Contract):
    hinge_id: Identifier
    stiffness_basis: Annotated[str, Field(min_length=1, max_length=2048)]
    yield_basis: Annotated[str, Field(min_length=1, max_length=2048)]
    hardening_basis: Annotated[str, Field(min_length=1, max_length=2048)]

    @model_validator(mode="after")
    def explicit_sources(self) -> Self:
        if not all(v.strip() for v in (self.stiffness_basis, self.yield_basis, self.hardening_basis)):
            raise ValueError("HINGE_PARAMETER_SOURCE_REQUIRED")
        return self


class HingePathDefinition(Contract):
    material_policy: Literal["fixed_geometry_bilinear_hinges"]
    settings: StaticPathSettings
    hinge_sources: Annotated[tuple[HingeParameterSource, ...], Field(max_length=256)]

    @model_validator(mode="after")
    def bound_sources(self) -> Self:
        if (self.settings.constitutive.shells
                or len({s.hinge_id for s in self.hinge_sources}) != len(self.hinge_sources)
                or {s.hinge_id for s in self.hinge_sources} != {h.id for h in self.settings.constitutive.hinges}):
            raise ValueError("HINGE_SOURCE_COVERAGE_OR_MATERIAL_POLICY")
        return self


class LayerParameterSource(Contract):
    element_id: Identifier
    layer_index: Annotated[int, Field(strict=True, ge=0, le=31)]
    thickness_basis: Annotated[str, Field(min_length=1, max_length=2048)]
    elastic_basis: Annotated[str, Field(min_length=1, max_length=2048)]
    yield_basis: Annotated[str, Field(min_length=1, max_length=2048)]
    hardening_basis: Annotated[str, Field(min_length=1, max_length=2048)]
    integration_basis: Annotated[str, Field(min_length=1, max_length=2048)]

    @model_validator(mode="after")
    def explicit_sources(self) -> Self:
        if not all(getattr(self, k).strip() for k in (
            "thickness_basis", "elastic_basis", "yield_basis", "hardening_basis", "integration_basis",
        )):
            raise ValueError("LAYER_PARAMETER_SOURCE_REQUIRED")
        return self


class LayeredPathDefinition(Contract):
    material_policy: Literal["fixed_geometry_j2_mitc4_layers"]
    settings: StaticPathSettings
    layer_sources: Annotated[tuple[LayerParameterSource, ...], Field(min_length=1, max_length=1500)]
    mass_policy: Literal["not_used_in_static_material_path"]
    transverse_shear: Literal["elastic_layer_integrated_5_over_6"]

    @model_validator(mode="after")
    def bound_sources(self) -> Self:
        shells = self.settings.constitutive.shells
        expected = {(s.element_id, i) for s in shells for i in range(len(s.layers))}
        actual = {(s.element_id, s.layer_index) for s in self.layer_sources}
        if (not shells or self.settings.constitutive.hinges or expected != actual
                or len(actual) != len(self.layer_sources)
                or 4 * sum(l.points for s in shells for l in s.layers) > 6000):
            raise ValueError("LAYER_SOURCE_COVERAGE_OR_MATERIAL_POLICY")
        return self


MaterialPathDefinition = Annotated[
    HingePathDefinition | LayeredPathDefinition, Field(discriminator="material_policy")
]


class HingeObservation(Contract):
    id: Identifier
    kind: Literal["hinge"]
    element_id: Identifier
    end: Literal["I", "J"]
    axis: Literal["RY", "RZ"]
    constitutive: Literal["bilinear_kinematic_hardening/1"]
    rotation: Scalar
    moment: Scalar
    plastic_rotation: Scalar
    backstress: Scalar
    accumulated_rotation: Annotated[Scalar, Field(ge=0)]


class LayerObservation(Contract):
    id: Identifier
    kind: Literal["layer"]
    constitutive: Literal["plane_stress_j2_isotropic_hardening/1"]
    element_id: Identifier
    in_plane_point: Annotated[int, Field(strict=True, ge=0, le=3)]
    layer_index: Annotated[int, Field(strict=True, ge=0, le=31)]
    thickness_point: Annotated[int, Field(strict=True, ge=0, le=2)]
    natural_coordinates: tuple[Scalar, Scalar]
    stress_basis: Literal["shell_local_membrane_x_y_xy"]
    transverse_shear: Literal["elastic"]
    z: Scalar
    strain: tuple[Scalar, Scalar, Scalar]
    stress: tuple[Scalar, Scalar, Scalar]
    plastic_strain: tuple[Scalar, Scalar, Scalar, Scalar, Scalar, Scalar]
    plastic_strain_basis: Literal["xx_yy_zz_engineering_xy_yz_xz"]
    strain_zz: Scalar
    equivalent_plastic_strain: Annotated[Scalar, Field(ge=0)]


MaterialObservation = Annotated[HingeObservation | LayerObservation, Field(discriminator="kind")]


class MaterialPathSample(Contract):
    step: Annotated[int, Field(strict=True, ge=0, le=2099)]
    phase: Literal["preload", "path"]
    target: Scalar
    load_factor: Scalar
    control_displacement: Scalar | None
    displacements: Annotated[tuple[Scalar, ...], Field(max_length=6000)]
    internal_coordinates: Annotated[tuple[Scalar, ...], Field(max_length=256)]
    constitutive: Annotated[tuple[MaterialObservation, ...], Field(max_length=6256)]
    residual: Annotated[Scalar, Field(ge=0)]
    support_actions: Annotated[tuple[Scalar, ...], Field(max_length=6000)]
    constraint_actions: Annotated[tuple[Scalar, ...], Field(max_length=6000)]
    base_wrench_global_origin: tuple[Scalar, Scalar, Scalar, Scalar, Scalar, Scalar]


class MaterialPathIteration(Contract):
    step: Annotated[int, Field(strict=True, ge=0, le=2099)]
    iteration: Annotated[int, Field(strict=True, ge=0, le=99)]
    residual: Annotated[Scalar, Field(ge=0)]
    control_error: Scalar
    displacement_change: Annotated[Scalar, Field(ge=0)] | None
    accepted_fraction: Annotated[Scalar, Field(gt=0, le=1)] | None


class MaterialStaticRaw(Contract):
    id: Identifier
    analysis: Literal["material_nonlinear_static"]
    algorithm: Literal["native-material-static-armijo/1", "native-material-static-armijo/2"]
    support_basis: Literal["equilibrium_actions_including_constraint_actions"]
    kinematics: Literal["small_strain_fixed_geometry"]
    dependency_hash: Hash
    settings: StaticPathSettings
    samples: Annotated[tuple[MaterialPathSample, ...], Field(min_length=1, max_length=2100)]
    iterations: Annotated[tuple[MaterialPathIteration, ...], Field(min_length=1, max_length=100000)]

    @model_validator(mode="after")
    def schedule_binding(self) -> Self:
        schedule = ([("preload", i / self.settings.preload_steps)
                     for i in range(1, self.settings.preload_steps + 1)] if self.settings.preload_case_id else [])
        schedule += [("path", v) for v in self.settings.targets]
        if (self.id != self.settings.id or len(schedule) != len(self.samples)
                or any(s.step != i or (s.phase, s.target) != schedule[i] for i, s in enumerate(self.samples))):
            raise ValueError("MATERIAL_PATH_SCHEDULE_INVALID")
        return self


class MaterialStaticQuality(Contract):
    version: Literal["native-material-static-quality/1"] = "native-material-static-quality/1"
    status: Literal["passed"] = "passed"
    basis: Literal["committed_constitutive_replay_and_augmented_equilibrium"] = "committed_constitutive_replay_and_augmented_equilibrium"
    sample_residuals: Annotated[tuple[Scalar, ...], Field(min_length=1, max_length=2100)]


class MaterialStaticReceipt(Contract):
    version: Literal["fea-material-static-receipt/1"] = "fea-material-static-receipt/1"
    revision_id: UUID
    compiled_hash: Hash
    runtime_source_hash: Hash
    dof_keys: Annotated[tuple[tuple[Identifier, Dof], ...], Field(min_length=1, max_length=6000)]
    raw: MaterialStaticRaw
    quality: MaterialStaticQuality

    @model_validator(mode="after")
    def dimensions(self) -> Self:
        n = len(self.dof_keys)
        if (len(set(self.dof_keys)) != n or len(self.quality.sample_residuals) != len(self.raw.samples)
                or any(v < 0 or v > self.raw.settings.newton.force_tolerance for v in self.quality.sample_residuals)
                or any(len(s.displacements) != n or len(s.support_actions) != n or len(s.constraint_actions) != n
                       or len(s.internal_coordinates) != len(self.raw.settings.constitutive.hinges) for s in self.raw.samples)):
            raise ValueError("MATERIAL_STATIC_RECEIPT_INVALID")
        return self
