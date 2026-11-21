"""Engine-independent static normalization and quality policy. No solver/storage imports."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.building_results import BuildingResultLocation
from fea_backend.domain.compilation import Hash
from fea_backend.domain.mesh_binding import FrozenMeshBinding
from fea_backend.domain.models import CaseFactor, Contract, Identifier, Scalar, Vector

QualityStatus = Literal["passed", "warning", "failed"]


class QualityPolicy(Contract):
    version: Literal["static-quality/1"] = "static-quality/1"
    warning_relative: Annotated[float, Field(gt=0, le=1e-8)] = 1e-10
    failure_relative: Annotated[float, Field(gt=0, le=1e-6)] = 1e-8
    force_absolute: Annotated[float, Field(gt=0, le=1e-5)] = 1e-7
    moment_absolute: Annotated[float, Field(gt=0, le=1e-5)] = 1e-7
    translation_absolute: Annotated[float, Field(gt=0, le=1e-10)] = 1e-12
    rotation_absolute: Annotated[float, Field(gt=0, le=1e-10)] = 1e-12
    energy_absolute: Annotated[float, Field(gt=0, le=1e-7)] = 1e-9

    @model_validator(mode="after")
    def ordered_thresholds(self) -> Self:
        if self.warning_relative > self.failure_relative:
            raise ValueError("Quality warning threshold exceeds failure threshold")
        return self


class DerivedStaticCase(Contract):
    id: Identifier
    kind: Literal["linear_add"] = "linear_add"
    terms: Annotated[tuple[CaseFactor, ...], Field(min_length=1, max_length=128)]


class EnvelopeSpec(Contract):
    id: Identifier
    case_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=128)]


class PostprocessSettings(Contract):
    version: Literal["fea-post/1"] = "fea-post/1"
    implementation_hash: Hash | None = Field(default=None, exclude_if=lambda v: v is None)
    policy: QualityPolicy = QualityPolicy()
    combinations: Annotated[tuple[DerivedStaticCase, ...], Field(max_length=32)] = ()
    envelopes: Annotated[tuple[EnvelopeSpec, ...], Field(max_length=32)] = ()
    max_field_rows: Annotated[int, Field(strict=True, ge=1, le=1_000_000)] = 200_000

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        ids = [c.id for c in self.combinations] + [e.id for e in self.envelopes]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate derived result case ID")
        return self


class QualityMetric(Contract):
    name: str
    case_id: Identifier | None = None
    unit: Literal["N", "N*m", "m", "rad", "J", "relative"]
    error: Scalar
    scale: Scalar
    warning_limit: Scalar
    failure_limit: Scalar
    status: QualityStatus
    basis: str

    @model_validator(mode="after")
    def metric_status_matches(self) -> Self:
        expected = (
            "failed"
            if self.error > self.failure_limit
            else ("warning" if self.error > self.warning_limit else "passed")
        )
        if (
            min(self.error, self.scale, self.warning_limit, self.failure_limit) < 0
            or self.warning_limit > self.failure_limit
            or self.status != expected
        ):
            raise ValueError("Quality metric status/threshold mismatch")
        return self


class QualityReport(Contract):
    policy: QualityPolicy
    status: QualityStatus
    metrics: tuple[QualityMetric, ...]
    equilibrium_origin: Vector
    scope: Literal["linear_static_numerical_checks"] = "linear_static_numerical_checks"
    design_code_checked: Literal[False] = False

    @model_validator(mode="after")
    def report_status_matches(self) -> Self:
        expected = (
            "failed"
            if any(m.status == "failed" for m in self.metrics)
            else ("warning" if any(m.status == "warning" for m in self.metrics) else "passed")
        )
        if not self.metrics or self.status != expected:
            raise ValueError("Quality report differs from measured metrics")
        return self


class ResultControl(Contract):
    building_location: BuildingResultLocation | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    station_reference: Literal["elastic_face"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    surface_side: Literal["top", "bottom"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    mesh_cell_id: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)
    value: Scalar
    case_id: Identifier
    entity_id: Identifier
    station: Scalar | None = None
    subelement_id: str | None = None
    side: Literal["right", "left", "interior"] | None = None
    point_index: int | None = Field(
        default=None, ge=0, le=8, strict=True, exclude_if=lambda v: v is None
    )
    coordinates: Vector | None = Field(default=None, exclude_if=lambda v: v is None)
    natural_coordinates: tuple[Scalar, Scalar] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


class ComponentExtrema(Contract):
    field: str
    component: str
    unit: str
    minimum: ResultControl
    maximum: ResultControl


class EnvelopeComponent(Contract):
    mesh_cell_id: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)
    envelope_id: Identifier
    field: str
    entity_id: Identifier
    subelement_id: str | None = None
    station: Scalar | None = None
    side: Literal["right", "left", "interior"] | None = None
    point_index: int | None = Field(
        default=None, ge=0, le=3, strict=True, exclude_if=lambda v: v is None
    )
    coordinates: Vector | None = Field(default=None, exclude_if=lambda v: v is None)
    natural_coordinates: tuple[Scalar, Scalar] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    component: str
    unit: str
    available: bool
    minimum: ResultControl | None
    maximum: ResultControl | None
    co_occurring_vector: Literal[False] = False

    @model_validator(mode="after")
    def mask_matches(self) -> Self:
        point = (self.point_index, self.coordinates, self.natural_coordinates)
        if self.point_index is not None and (
            any(v is None for v in point)
            or self.station is not None
            or self.side is not None
            or self.subelement_id is not None
            or self.field not in {"plane_stress", "plane_strain"}
        ):
            raise ValueError("Envelope integration point metadata is inconsistent")
        if self.point_index is None and self.natural_coordinates is not None:
            raise ValueError("Envelope natural coordinates require a point index")
        for control in (self.minimum, self.maximum):
            if (
                control is not None
                and self.point_index is not None
                and (
                    control.point_index != self.point_index
                    or control.coordinates != self.coordinates
                    or control.natural_coordinates != self.natural_coordinates
                )
            ):
                raise ValueError("Envelope point and control locations differ")
        if self.available != (self.minimum is not None and self.maximum is not None):
            raise ValueError("Envelope availability/control mismatch")
        return self


class ResultSummary(Contract):
    field_rows: int
    case_ids: tuple[Identifier, ...]
    extrema: tuple[ComponentExtrema, ...]
    extrema_basis: Literal[
        "uniform_EB_polynomial_candidates",
        "raw_integration_points",
        "member_polynomial_candidates_and_raw_integration_points",
        "shell_gauss_points_and_member_polynomial_candidates",
        "building_monitors_interfaces_and_existing_field_candidates",
    ] = "uniform_EB_polynomial_candidates"
    stress_scope: Literal[
        "axial_contribution_only_no_fibers",
        "plane_tensor_including_sigma_zz",
        "member_axial_only_and_plane_tensor_including_sigma_zz",
        "shell_top_bottom_plane_stress_and_member_axial_only",
    ] = "axial_contribution_only_no_fibers"


class NormalizationMetadata(Contract):
    mesh: FrozenMeshBinding | None = Field(default=None, exclude_if=lambda v: v is None)
    version: Literal["fea-post/1"] = "fea-post/1"
    implementation_hash: Hash
    policy_hash: Hash
    raw_checksum: Hash
    revision_hash: Hash
    plan_hash: Hash
    compiled_hash: Hash
    axes: tuple[
        Literal[
            "static_case",
            "entity",
            "station",
            "integration_point",
            "surface_side",
            "component",
            "building_interface",
            "monitor",
        ],
        ...,
    ] = (
        "static_case",
        "entity",
        "station",
        "component",
    )
    dtype: Literal["float64"] = "float64"
    member_signs: Literal["traction_on_positive_x_cut_face", "not_applicable_plane_tensor"] = (
        "traction_on_positive_x_cut_face"
    )
    quality: QualityReport
    summary: ResultSummary
    envelopes: tuple[EnvelopeComponent, ...] = ()
