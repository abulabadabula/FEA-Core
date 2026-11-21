"""Minimal shared ports data. Types do not imply runtime implementations exist."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.body_results import BodyExecutionRaw
from fea_backend.domain.building_results import (
    PIER_FIELDS,
    STORY_FIELDS,
    BuildingComponentControl,
    BuildingResultLocation,
)
from fea_backend.domain.compilation import CompilerData, ValidationReport
from fea_backend.domain.diaphragm_results import DiaphragmExecutionRaw
from fea_backend.domain.equal_results import EqualExecutionRaw
from fea_backend.domain.modal import ModalProvenance, ModalRawResult
from fea_backend.domain.models import Contract, Dof, Identifier, Issue, Positive, Scalar, Vector
from fea_backend.domain.numerics import NativeRawData
from fea_backend.domain.plane import PlaneExecutionRaw
from fea_backend.domain.planning import (
    CandidateDecision,
    PlanExecution,
    PlanSettings,
    Requirements,
    ResourceEstimate,
    SolverOption,
    SolverSelection,
)
from fea_backend.domain.results import NormalizationMetadata
from fea_backend.domain.shell_results import ShellRawData
from fea_backend.domain.spatial_results import SpatialRawData


class Principal(Contract):
    principal_id: UUID
    tenant_id: UUID
    scopes: frozenset[str]


class ProjectScope(Contract):
    tenant_id: UUID
    project_id: UUID
    principal_id: UUID
    credential_id: UUID | None = None
    identity_binding_id: UUID | None = None
    identity_expires_at: datetime | None = None


class ModelRevisionSnapshot(Contract):
    schema_version: Literal["fea-model/1.0"] = "fea-model/1.0"
    revision_id: UUID
    project: ProjectScope
    source_hash: str
    content_hash: str
    # Bytes make the frozen snapshot deeply immutable even for source metadata.
    canonical_json: bytes
    source_json: bytes


class EntityMap(Contract):
    analysis_entity_id: Identifier
    source_entity_id: Identifier
    entity_kind: Literal["node", "element"] | None = None
    solver_index: int | None = None


class AnalysisModel(CompilerData):
    revision_id: UUID
    revision_hash: str
    compiler_version: str
    dofs: tuple[tuple[Identifier, Dof], ...]
    entity_map: tuple[EntityMap, ...]


class CompilationResult(Contract):
    report: ValidationReport
    model: AnalysisModel | None


class AnalysisRequest(Contract):
    kind: Literal["linear_static", "modal", "response_spectrum", "modal_time_history"]
    case_ids: tuple[Identifier, ...]
    output_fields: tuple[str, ...]
    wall_time_seconds: Positive
    memory_mib: Positive


class CapabilityRule(Contract):
    dimension: Literal[2, 3]
    formulation: str
    analysis: str
    constraints: tuple[str, ...]
    loads: tuple[str, ...]
    outputs: tuple[str, ...]
    # Legacy M02 descriptors remain readable, but cannot pass M08 verification.
    rule_id: str = ""
    elements: tuple[str, ...] = ()
    materials: tuple[str, ...] = ()
    analyses: tuple[str, ...] = ()
    mass: tuple[str, ...] = ()
    postprocessing: tuple[str, ...] = Field(default=(), exclude_if=lambda v: not v)
    # A mixed rule must not advertise member-only outputs for a pure membrane.
    requires_any_elements: tuple[str, ...] = Field(default=(), exclude_if=lambda v: not v)
    requires_materials: tuple[str, ...] = Field(default=(), exclude_if=lambda v: not v)
    # Empty means a historical descriptor, not a compiler-policy promise.
    shell_policies: tuple[str, ...] = Field(default=(), exclude_if=lambda v: not v)
    constraint_policies: tuple[str, ...] = Field(default=(), exclude_if=lambda v: not v)


class SolverCapabilities(Contract):
    engine: str
    engine_version: str
    adapter_version: str
    verified_rules: tuple[CapabilityRule, ...] = ()
    result_stage: Literal["raw", "certified", "modal"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    recovery_version: str | None = Field(default=None, exclude_if=lambda v: v is None)
    default_options: tuple[SolverOption, ...] = Field(default=(), exclude_if=lambda v: not v)
    raw_schema_version: (
        Literal[
            "fea-native-raw/1.0",
            "fea-pynite-raw/1.0",
            "fea-native3d-raw/1.0",
            "fea-shell-execution/1.0",
            "fea-connected3d-raw/1.0",
            "fea-plane-execution/1.0",
            "fea-equal-execution/1.0",
            "fea-diaphragm-execution/1.0",
            "fea-body-execution/1.0",
            "fea-modal-raw/1",
        ]
        | None
    ) = Field(default=None, exclude_if=lambda v: v is None)


class AnalysisPlan(Contract):
    plan_id: UUID
    revision_id: UUID
    revision_hash: str
    plan_hash: str
    request: AnalysisRequest
    solver: SolverCapabilities
    # Legacy M02 payloads remain readable; execution requires a complete frozen payload.
    execution: PlanExecution | None = None


class PlanInput(Contract):
    analysis: AnalysisRequest
    solver: SolverSelection = SolverSelection()
    settings: PlanSettings = PlanSettings()


class PlanPreview(Contract):
    plan: AnalysisPlan | None
    code: str
    requirements: Requirements
    candidates: tuple[CandidateDecision, ...]
    issues: tuple[Issue, ...] = ()
    resource_estimate: ResourceEstimate = ResourceEstimate()
    persisted: Literal[False] = False


class ArtifactRef(Contract):
    artifact_id: UUID
    checksum: str
    byte_length: int = Field(ge=0)
    media_type: str


class ResultField(Contract):
    building_controls: tuple[BuildingComponentControl, ...] = Field(
        default=(), max_length=2, exclude_if=lambda v: not v
    )
    co_occurring_vector: Literal[False] | None = Field(default=None, exclude_if=lambda v: v is None)
    building_location: BuildingResultLocation | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    generated_for_member: str | None = Field(default=None, exclude_if=lambda v: v is None)
    rigid_reference_node_id: str | None = Field(default=None, exclude_if=lambda v: v is None)
    station_reference: Literal["elastic_face"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    field: Literal[
        "nodal_translation",
        "nodal_rotation",
        "support_force",
        "support_moment",
        "constraint_force",
        "constraint_moment",
        "member_force",
        "member_moment",
        "member_displacement",
        "member_rotation",
        "member_axial_stress",
        "plane_stress",
        "plane_strain",
        "shell_membrane_force",
        "shell_bending_moment",
        "shell_shear_force",
        "shell_surface_stress",
        "story_translation",
        "story_rotation",
        "story_drift",
        "story_drift_ratio",
        "story_max_drift_ratio",
        "story_force",
        "story_moment",
        "pier_force",
        "pier_moment",
    ]
    unit: Literal["m", "rad", "N", "N*m", "Pa", "1", "N/m", "N*m/m"]
    coordinate_system: Literal["global", "local"]
    location: Literal[
        "node", "support", "member_station", "integration_point", "story", "section_cut"
    ]
    entity_id: Identifier
    case_id: Identifier
    components: tuple[Scalar | None, ...]
    component_names: tuple[str, ...] = Field(default=(), exclude_if=lambda v: not v)
    availability: tuple[bool, ...] = Field(default=(), exclude_if=lambda v: not v)
    analysis_entity_id: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)
    mesh_cell_id: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)
    station: Scalar | None = Field(default=None, exclude_if=lambda v: v is None)
    subelement_id: str | None = Field(default=None, exclude_if=lambda v: v is None)
    side: Literal["right", "left", "interior"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    coordinates: Vector | None = Field(default=None, exclude_if=lambda v: v is None)
    local_axes: tuple[Vector, Vector, Vector] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    point_index: int | None = Field(
        default=None, ge=0, le=8, strict=True, exclude_if=lambda v: v is None
    )
    natural_coordinates: tuple[Scalar, Scalar] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    topology: Literal["plane3", "plane4", "shell3", "shell4"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    formulation: (
        Literal[
            "plane-stress",
            "plane-strain",
            "mindlin_mitc4",
            "q4_membrane",
            "cst_membrane",
            "kirchhoff_adini",
            "q4_adini",
        ]
        | None
    ) = Field(default=None, exclude_if=lambda v: v is None)
    integration_measure: Positive | None = Field(default=None, exclude_if=lambda v: v is None)
    basis: (
        Literal[
            "raw_integration_points_global_XY",
            "linear_combination_at_integration_points_global_XY",
            "shell_local_gauss_points",
        ]
        | None
    ) = Field(default=None, exclude_if=lambda v: v is None)

    surface_side: Literal["top", "bottom"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def units_and_locations_match(self) -> "ResultField":
        expected = {
            "story_translation": ("m", "story"),
            "story_rotation": ("rad", "story"),
            "story_drift": ("m", "story"),
            "story_drift_ratio": ("1", "story"),
            "story_max_drift_ratio": ("1", "story"),
            "story_force": ("N", "section_cut"),
            "story_moment": ("N*m", "section_cut"),
            "pier_force": ("N", "section_cut"),
            "pier_moment": ("N*m", "section_cut"),
            "nodal_translation": ("m", "node"),
            "nodal_rotation": ("rad", "node"),
            "support_force": ("N", "support"),
            "support_moment": ("N*m", "support"),
            "constraint_force": ("N", "node"),
            "constraint_moment": ("N*m", "node"),
            "member_force": ("N", "member_station"),
            "member_moment": ("N*m", "member_station"),
            "member_displacement": ("m", "member_station"),
            "member_rotation": ("rad", "member_station"),
            "member_axial_stress": ("Pa", "member_station"),
            "plane_stress": ("Pa", "integration_point"),
            "plane_strain": ("1", "integration_point"),
            "shell_membrane_force": ("N/m", "integration_point"),
            "shell_bending_moment": ("N*m/m", "integration_point"),
            "shell_shear_force": ("N/m", "integration_point"),
            "shell_surface_stress": ("Pa", "integration_point"),
        }
        if (self.unit, self.location) != expected[self.field]:
            raise ValueError("RESULT_FIELD_INVALID: incompatible unit or location")
        is_building = self.field in STORY_FIELDS + PIER_FIELDS
        if is_building != (self.building_location is not None):
            raise ValueError(
                "BUILDING_RESULT_INVALID: building location required only for building fields"
            )
        if self.building_location is not None:
            loc = self.building_location
            building_names, basis = {
                "story_translation": ({"UX", "UY", "UZ"}, "declared_rigid_floor_reference"),
                "story_rotation": ({"RZ"}, "declared_rigid_floor_reference"),
                "story_drift": ({"DX", "DY"}, "paired_physical_nodes"),
                "story_drift_ratio": ({"DX", "DY"}, "paired_physical_nodes"),
                "story_max_drift_ratio": ({"DX", "DY"}, "componentwise_monitor_extrema"),
                "story_force": ({"FX", "FY", "FZ"}, "mesh_aligned_upper_assembly"),
                "story_moment": ({"MX", "MY", "MZ"}, "mesh_aligned_upper_assembly"),
                "pier_force": ({"FX", "FY", "FZ"}, "mesh_aligned_pier_interface"),
                "pier_moment": ({"MX", "MY", "MZ"}, "mesh_aligned_pier_interface"),
            }[self.field]
            if (
                self.entity_id != loc.definition_id
                or (self.field in STORY_FIELDS and loc.story_id != loc.definition_id)
                or loc.basis != basis
                or self.coordinate_system != "global"
                or (self.coordinates is None and self.field != "story_max_drift_ratio")
                or not self.component_names
                or not set(self.component_names) <= building_names
                or len(set(self.component_names)) != len(self.component_names)
                or not all(self.availability)
                or any(v is None for v in self.components)
                or any(
                    v is not None
                    for v in (self.station, self.side, self.subelement_id, self.local_axes)
                )
            ):
                raise ValueError("BUILDING_RESULT_INVALID: incompatible field provenance")
        if self.field == "story_max_drift_ratio":
            assert self.building_location is not None
            if (
                self.co_occurring_vector is not False
                or self.coordinates is not None
                or tuple(c.component for c in self.building_controls) != ("DX", "DY")
                or any(
                    (
                        c.location.building_id,
                        c.location.story_id,
                        c.location.definition_id,
                        c.location.elevation,
                        c.location.story_height,
                    )
                    != (
                        self.building_location.building_id,
                        self.building_location.story_id,
                        self.entity_id,
                        self.building_location.elevation,
                        self.building_location.story_height,
                    )
                    for c in self.building_controls
                )
            ):
                raise ValueError(
                    "BUILDING_RESULT_INVALID: maxima require separate component controls"
                )
        elif self.building_controls or self.co_occurring_vector is not None:
            raise ValueError("BUILDING_RESULT_INVALID: component controls require monitor maxima")
        if self.availability or self.component_names:
            if len(self.availability) != len(self.components) or len(self.component_names) != len(
                self.components
            ):
                raise ValueError("Result mask/component lengths differ")
            if any(
                a != (v is not None)
                for a, v in zip(self.availability, self.components, strict=True)
            ):
                raise ValueError("Unavailable components must be null, available components finite")
        elif any(v is None for v in self.components):
            raise ValueError("Null components require explicit availability")
        if self.location == "member_station" and (
            self.station is None
            or self.station < 0
            or self.coordinates is None
            or self.local_axes is None
            or self.analysis_entity_id is None
            or self.side is None
        ):
            raise ValueError("Member station requires physical source/axis/location metadata")
        if self.station_reference is not None and self.location != "member_station":
            raise ValueError("Elastic face station reference requires a member field")
        point_metadata = (
            self.point_index,
            self.natural_coordinates,
            self.topology,
            self.formulation,
            self.integration_measure,
            self.basis,
        )
        if self.field.startswith("shell_"):
            shell_names = {
                "shell_membrane_force": {"NXX", "NYY", "NXY"},
                "shell_bending_moment": {"MXX", "MYY", "MXY"},
                "shell_shear_force": {"QX", "QY"},
                "shell_surface_stress": {"SXX", "SYY", "TXY"},
            }[self.field]
            if (
                any(v is None for v in point_metadata)
                or self.coordinates is None
                or self.local_axes is None
                or self.analysis_entity_id is None
                or self.coordinate_system != "local"
                or self.topology not in {"shell3", "shell4"}
                or (self.topology == "shell3") != (self.formulation == "cst_membrane")
                or (self.formulation == "cst_membrane" and self.point_index != 0)
                or self.formulation
                not in {
                    "mindlin_mitc4",
                    "q4_membrane",
                    "cst_membrane",
                    "kirchhoff_adini",
                    "q4_adini",
                }
                or (
                    self.formulation in {"mindlin_mitc4", "q4_membrane"}
                    and (self.point_index is None or self.point_index > 3)
                )
                or (
                    self.formulation in {"q4_membrane", "cst_membrane"}
                    and self.field in {"shell_bending_moment", "shell_shear_force"}
                )
                or (self.formulation == "kirchhoff_adini" and self.field == "shell_membrane_force")
                or self.basis != "shell_local_gauss_points"
                or not self.component_names
                or not set(self.component_names) <= shell_names
                or len(set(self.component_names)) != len(self.component_names)
                or not all(self.availability)
                or (self.field == "shell_surface_stress") != (self.surface_side is not None)
                or self.station is not None
                or self.side is not None
                or self.subelement_id is not None
            ):
                raise ValueError(
                    "Shell point requires local axes, exact formulation and surface metadata"
                )
        elif self.location == "integration_point":
            names = (
                ("SXX", "SYY", "TXY", "SZZ")
                if self.field == "plane_stress"
                else ("EXX", "EYY", "GXY", "EZZ")
            )
            if (
                any(v is None for v in point_metadata)
                or self.coordinates is None
                or self.analysis_entity_id is None
                or self.coordinate_system != "global"
                or self.topology not in {"plane3", "plane4"}
                or self.formulation not in {"plane-stress", "plane-strain"}
                or self.basis
                not in {
                    "raw_integration_points_global_XY",
                    "linear_combination_at_integration_points_global_XY",
                }
                or not self.component_names
                or len(set(self.component_names)) != len(self.component_names)
                or not set(self.component_names) <= set(names)
                or not all(self.availability)
                or self.station is not None
                or self.side is not None
                or self.subelement_id is not None
                or self.local_axes is not None
                or (self.topology == "plane3" and self.point_index != 0)
                or (
                    self.topology == "plane4" and (self.point_index is None or self.point_index > 3)
                )
            ):
                raise ValueError(
                    "Plane integration point requires unsmoothed tensor and physical point metadata"
                )
        elif any(v is not None for v in point_metadata):
            raise ValueError("Integration point metadata requires a plane field")
        if self.surface_side is not None and self.field != "shell_surface_stress":
            raise ValueError("Surface side requires shell surface stress")
        if self.mesh_cell_id is not None and self.location != "integration_point":
            raise ValueError("Mesh cell identity requires a plane integration point")
        return self


class RawResult(Contract):
    """Adapter output, before M11 quality certification."""

    attempt_id: UUID
    fields: tuple[ResultField, ...]
    diagnostics: tuple[Issue, ...]
    modal_data: ModalRawResult | None = Field(default=None, exclude_if=lambda v: v is None)
    native_data: NativeRawData | None = Field(default=None, exclude_if=lambda v: v is None)
    spatial_data: SpatialRawData | None = Field(default=None, exclude_if=lambda v: v is None)
    shell_data: ShellRawData | None = Field(default=None, exclude_if=lambda v: v is None)
    plane_data: PlaneExecutionRaw | None = Field(default=None, exclude_if=lambda v: v is None)
    equal_data: EqualExecutionRaw | None = Field(default=None, exclude_if=lambda v: v is None)
    body_data: BodyExecutionRaw | None = Field(default=None, exclude_if=lambda v: v is None)
    diaphragm_data: DiaphragmExecutionRaw | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


class ResultManifest(Contract):
    schema_version: Literal["fea-result/1.0"] = "fea-result/1.0"
    result_id: UUID
    revision_id: UUID
    plan_id: UUID
    attempt_id: UUID
    engine: str
    engine_version: str
    adapter_version: str
    artifacts: tuple[ArtifactRef, ...]
    postprocessor_version: Literal["fea-post/1", "native-modal-quality/1"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    raw_checksum: str | None = Field(default=None, exclude_if=lambda v: v is None)


class ResultBundle(Contract):
    """M11 owns normalization and quality; workers publish this only after validation."""

    manifest: ResultManifest
    quality: Literal["passed", "warning", "failed"]
    fields: tuple[ResultField, ...]
    issues: tuple[Issue, ...]
    normalization: NormalizationMetadata | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def quality_matches(self) -> "ResultBundle":
        if self.normalization is not None and self.quality != self.normalization.quality.status:
            raise ValueError("Bundle quality differs from numerical report")
        if self.normalization is not None and (
            self.manifest.postprocessor_version != self.normalization.version
            or self.manifest.raw_checksum != self.normalization.raw_checksum
            or len(self.fields) != self.normalization.summary.field_rows
        ):
            raise ValueError("Normalized result manifest/row provenance differs")
        return self


class ModalBundle(Contract):
    """Typed modal normalization, never a static ResultBundle."""

    manifest: ResultManifest
    normalization: ModalProvenance
    raw: ModalRawResult

    @property
    def quality(self) -> Literal["passed", "failed"]:
        return self.normalization.quality.status
