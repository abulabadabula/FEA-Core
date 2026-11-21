"""Engine/database-independent compiler inputs and indexed finite-element data."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.body import BodyReduction
from fea_backend.domain.diaphragm import DiaphragmReduction
from fea_backend.domain.equal import EqualReduction
from fea_backend.domain.models import (
    CaseFactor,
    Contract,
    Dof,
    FrameStiffnessModifiers,
    Identifier,
    Issue,
    Material,
    PatternFactor,
    Positive,
    Scalar,
    Section,
    SurfaceStiffnessModifiers,
    Vector,
)
from fea_backend.domain.spatial_connections import RigidFrameGeometry, SpatialReduction

Hash = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]


class PrescribedDisplacement(Contract):
    node_id: Identifier
    dof: Dof
    value: Scalar  # m for translation, rad for rotation; only existing supported DOFs


class CompileSettings(Contract):
    shell_policy: Literal[
        "reject",
        "mitc4_rectangular_cartesian",
        "rectangular_surface_cartesian",
        "planar_surface_cartesian",
    ] = Field(default="reject", exclude_if=lambda v: v == "reject")
    constraint_policy: Literal[
        "body_rigid_offline",
        "body_rigid_2d",
        "reject",
        "equal_2d_offline",
        "equal_2d",
        "diaphragm_xy_2d_offline",
        "diaphragm_xy_2d",
        "spatial_rigid_3d",
    ] = Field(default="reject", exclude_if=lambda value: value == "reject")
    length_tolerance: Annotated[
        float, Field(ge=1e-15, le=1.0, allow_inf_nan=False, strict=True)
    ] = 1e-9
    jacobian_tolerance: Annotated[
        float, Field(ge=1e-30, le=1e4, allow_inf_nan=False, strict=True)
    ] = 1e-14
    reference_axis: Vector = (0.0, 1.0, 0.0)
    coordinate_limit: Annotated[float, Field(ge=1.0, le=1e15, allow_inf_nan=False, strict=True)] = (
        1e12
    )
    max_nodes: Annotated[int, Field(ge=1, le=50_000, strict=True)] = 10_000
    max_elements: Annotated[int, Field(ge=1, le=50_000, strict=True)] = 10_000
    max_cases: Annotated[int, Field(ge=1, le=10_000, strict=True)] = 1_000
    max_loads: Annotated[int, Field(ge=1, le=100_000, strict=True)] = 50_000
    topology_check_budget: Annotated[int, Field(ge=1, le=1_000_000, strict=True)] = 100_000
    prescribed_displacements: tuple[PrescribedDisplacement, ...] = ()


class CompileRequest(Contract):
    revision_id: UUID
    revision_hash: Hash
    settings: CompileSettings = CompileSettings()


class ValidationReport(Contract):
    revision_hash: Hash
    validator_version: str
    settings_hash: Hash
    issues: tuple[Issue, ...]
    compilation_ready: bool
    analysis_ready: Literal[False] = False
    stability_checked: Literal[False] = False


class DofEntry(Contract):
    index: Annotated[int, Field(ge=0)]
    node_id: Identifier
    analysis_node_id: Identifier
    dof: Dof
    prescribed_value: Scalar | None


class DofMap(Contract):
    entries: tuple[DofEntry, ...] = ()
    free_indices: tuple[int, ...] = ()
    constrained_indices: tuple[int, ...] = ()


class CompiledNode(Contract):
    generated_for_member: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)
    rigid_reference_node_id: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)
    analysis_id: Identifier
    source_id: Identifier
    solver_index: int
    coordinates: Vector
    dof_indices: tuple[int, ...]


class CompiledElement(Contract):
    stiffness_modifiers: (
        Annotated[FrameStiffnessModifiers | SurfaceStiffnessModifiers, Field(discriminator="kind")]
        | None
    ) = Field(default=None, exclude_if=lambda v: v is None)
    rigid_ends: RigidFrameGeometry | None = Field(default=None, exclude_if=lambda v: v is None)
    analysis_id: Identifier
    source_id: Identifier
    solver_index: int
    kind: Literal["truss2d", "frame2d", "frame3d", "plane3", "plane4", "shell3", "shell4"]
    formulation: str
    node_indices: tuple[int, ...]
    dof_indices: tuple[int, ...]
    local_axes: tuple[Vector, Vector, Vector]  # global-to-local rows; right-handed
    measure: Positive  # length m or area m²
    jacobians: tuple[Scalar, ...] = ()
    section: Section
    releases_i: tuple[Dof, ...] = ()
    releases_j: tuple[Dof, ...] = ()


class CompiledLoad(Contract):
    rigid_zone_parent: str | None = Field(default=None, exclude_if=lambda v: v is None)
    source_id: Identifier
    pattern_id: Identifier
    target_analysis_id: Identifier
    kind: Literal["nodal", "uniform_frame", "body_force", "edge_traction", "surface_traction"]
    origin: Literal["explicit", "self_weight"] = "explicit"
    coordinate_system: Literal["global", "local"]
    values: Vector = (0.0, 0.0, 0.0)
    nodal_values: tuple[tuple[int, Scalar], ...] = ()
    edge: Annotated[int, Field(ge=0, le=3, strict=True)] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

    @model_validator(mode="after")
    def edge_load_mapping(self) -> Self:
        if (self.kind == "edge_traction") != (self.edge is not None):
            raise ValueError("Only edge traction requires an explicit edge index")
        if self.kind == "edge_traction" and (
            self.coordinate_system != "global"
            or self.values[2] != 0
            or self.origin != "explicit"
            or self.nodal_values
        ):
            raise ValueError("Edge traction must be explicit global XY surface traction")
        return self


class CompiledPattern(Contract):
    id: Identifier
    name: str
    self_weight_multiplier: Scalar


class CompiledCase(Contract):
    id: Identifier
    kind: Literal["linear_static", "linear_add", "envelope"]
    dependencies: tuple[Identifier, ...] = ()
    patterns: tuple[PatternFactor, ...] = ()
    cases: tuple[CaseFactor, ...] = ()


# Extension ports accept these same immutable inputs/maps; no plugin is advertised as installed.
class PluginProvenance(Contract):
    kind: Literal["mesh", "mpc", "mass"]
    version: str
    input_hash: Hash
    output_hash: Hash


class CompilerData(Contract):
    spatial_reduction: SpatialReduction | None = Field(default=None, exclude_if=lambda v: v is None)
    body_reduction: BodyReduction | None = Field(default=None, exclude_if=lambda v: v is None)
    diaphragm_reduction: DiaphragmReduction | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    equal_reduction: EqualReduction | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    settings: CompileSettings = CompileSettings()
    settings_hash: str = ""
    compiled_hash: str = ""
    canonical_snapshot: bytes = b""
    dof_map: DofMap = DofMap()
    nodes: tuple[CompiledNode, ...] = ()
    elements: tuple[CompiledElement, ...] = ()
    materials: tuple[Material, ...] = ()
    patterns: tuple[CompiledPattern, ...] = ()
    loads: tuple[CompiledLoad, ...] = ()
    cases: tuple[CompiledCase, ...] = ()
    plugin_provenance: tuple[PluginProvenance, ...] = ()
