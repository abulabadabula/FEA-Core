"""fea-model/1.0. SI inputs; incomplete imports live in a separate draft envelope."""

import math
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

Scalar = Annotated[float, Field(allow_inf_nan=False, strict=True)]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False, strict=True)]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$")]
Vector = tuple[Scalar, Scalar, Scalar]
Dof = Literal["UX", "UY", "UZ", "RX", "RY", "RZ"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Issue(Contract):
    code: str
    message: str
    pointer: str = ""
    entity_ids: tuple[str, ...] = ()
    stage: Literal["input", "reference", "geometry", "physical", "capability", "numerical"]
    severity: Literal["error", "warning", "info"] = "error"
    retryable: bool = False


class Units(Contract):
    force: Literal["N"] = "N"
    length: Literal["m"] = "m"
    mass: Literal["kg"] = "kg"
    time: Literal["s"] = "s"
    angle: Literal["rad"] = "rad"


class Coordinates(Contract):
    plane: Literal["XY", "XYZ"]
    up_axis: Literal["Y", "Z"]
    handedness: Literal["right"] = "right"


class Node(Contract):
    id: Identifier
    coordinates: Vector


class Material(Contract):
    id: Identifier
    kind: Literal["isotropic_elastic"] = "isotropic_elastic"
    E: Positive
    nu: Annotated[float, Field(gt=-1, lt=0.5, allow_inf_nan=False)] | None = None
    mass_density: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    G: Positive | None = None

    @model_validator(mode="after")
    def consistent_shear(self) -> Self:
        if self.G is not None:
            if self.nu is None or not math.isclose(
                self.G, self.E / (2 * (1 + self.nu)), rel_tol=1e-9
            ):
                raise ValueError("MATERIAL_INCONSISTENT: G must equal E/(2*(1+nu))")
        return self


class Truss2DSection(Contract):
    id: Identifier
    kind: Literal["truss2d"] = "truss2d"
    material_id: Identifier
    A: Positive


class Frame2DSection(Contract):
    id: Identifier
    kind: Literal["frame2d"] = "frame2d"
    material_id: Identifier
    A: Positive
    Iz: Positive


class SectionPropertySource(Contract):
    method: Literal["explicit"] = "explicit"
    version: Annotated[str, Field(min_length=1, max_length=128)] = "section-input/1"
    unit: Literal["mm4", "mm2"]
    source: Annotated[str, Field(min_length=1, max_length=1000)]

    @model_validator(mode="after")
    def nonblank(self) -> Self:
        if not self.version.strip() or not self.source.strip():
            raise ValueError("Section property version and source must not be blank")
        return self


class Frame3DSection(Contract):
    id: Identifier
    kind: Literal["frame3d"] = "frame3d"
    material_id: Identifier
    A: Positive
    Iy: Positive
    Iz: Positive
    J: Positive
    torsion_source: SectionPropertySource | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    shear_area_source: SectionPropertySource | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    Ay: Positive | None = Field(default=None, exclude_if=lambda v: v is None)
    Az: Positive | None = Field(default=None, exclude_if=lambda v: v is None)
    shear_area_basis: Literal["effective_includes_shear_correction"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def shear_pair(self) -> Self:
        supplied = (self.Ay is not None, self.Az is not None, self.shear_area_basis is not None)
        if any(supplied) and not all(supplied):
            raise ValueError("Explicit effective Ay/Az and shear_area_basis are required together")
        if self.torsion_source is not None and self.torsion_source.unit != "mm4":
            raise ValueError("Torsion source requires mm4 input units")
        if self.shear_area_source is not None and (
            not all(supplied) or self.shear_area_source.unit != "mm2"
        ):
            raise ValueError("Shear source requires explicit effective Ay/Az and mm2 input units")
        return self


class SurfaceSection(Contract):
    id: Identifier
    kind: Literal["surface"] = "surface"
    material_id: Identifier
    thickness: Positive
    behavior: Literal[
        "plane-stress", "plane-strain", "Shell-Thin", "Shell-Thick", "Membrane", "Plate-Thin"
    ]


Section = Annotated[
    Truss2DSection | Frame2DSection | Frame3DSection | SurfaceSection, Field(discriminator="kind")
]


class Truss2D(Contract):
    id: Identifier
    kind: Literal["truss2d"] = "truss2d"
    formulation: Literal["linear_axial"] = "linear_axial"
    node_ids: tuple[Identifier, Identifier]
    section_id: Identifier


class Frame2D(Contract):
    id: Identifier
    kind: Literal["frame2d"] = "frame2d"
    formulation: Literal["euler_bernoulli"] = "euler_bernoulli"
    node_ids: tuple[Identifier, Identifier]
    section_id: Identifier
    # Empty extensions must be omitted by both Python/JSON dumps: old canonical bytes
    # have no release keys. Nonempty values explicitly denote member-local RZ releases.
    releases_i: tuple[Literal["RZ"], ...] = Field(default=(), exclude_if=lambda value: not value)
    releases_j: tuple[Literal["RZ"], ...] = Field(default=(), exclude_if=lambda value: not value)


class FrameEndGeometry(Contract):
    """Explicit global centroid offsets and fully rigid six-DOF end lengths, SI."""

    offset_i: Vector = (0.0, 0.0, 0.0)
    offset_j: Vector = (0.0, 0.0, 0.0)
    rigid_length_i: Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)] = 0.0
    rigid_length_j: Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)] = 0.0


ReductionFactor = Annotated[float, Field(gt=0, le=1, allow_inf_nan=False, strict=True)]


class FrameStiffnessModifiers(Contract):
    kind: Literal["frame"] = "frame"
    basis: Annotated[str, Field(min_length=1, max_length=512)]
    axial: ReductionFactor = 1.0
    torsion: ReductionFactor = 1.0
    bending_y: ReductionFactor = 1.0
    bending_z: ReductionFactor = 1.0
    shear_y: ReductionFactor = 1.0
    shear_z: ReductionFactor = 1.0


class SurfaceStiffnessModifiers(Contract):
    kind: Literal["surface"] = "surface"
    basis: Annotated[str, Field(min_length=1, max_length=512)]
    membrane_x: ReductionFactor = 1.0
    membrane_y: ReductionFactor = 1.0
    membrane_xy: ReductionFactor = 1.0
    bending_x: ReductionFactor = 1.0
    bending_y: ReductionFactor = 1.0
    bending_xy: ReductionFactor = 1.0
    shear_xz: ReductionFactor = 1.0
    shear_yz: ReductionFactor = 1.0


class Frame3D(Contract):
    id: Identifier
    kind: Literal["frame3d"] = "frame3d"
    formulation: Literal["euler_bernoulli", "timoshenko"] = "euler_bernoulli"
    node_ids: tuple[Identifier, Identifier]
    section_id: Identifier
    rotation: Scalar = 0
    releases_i: tuple[Dof, ...] = ()
    releases_j: tuple[Dof, ...] = ()
    release_coordinates: Literal["local"] = "local"
    end_geometry: FrameEndGeometry | None = Field(default=None, exclude_if=lambda v: v is None)
    stiffness_modifiers: FrameStiffnessModifiers | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


class RectangularOpening(Contract):
    """Metres along ordered rectangle edges 0->1 (u) and 0->3 (v)."""

    id: Identifier
    u_min_m: Scalar
    u_max_m: Scalar
    v_min_m: Scalar
    v_max_m: Scalar


class Surface(Contract):
    id: Identifier
    kind: Literal["surface"] = "surface"
    formulation: Literal[
        "plane-stress", "plane-strain", "Shell-Thin", "Shell-Thick", "Membrane", "Plate-Thin"
    ]
    node_ids: Annotated[tuple[Identifier, ...], Field(min_length=3)]
    section_id: Identifier
    stiffness_modifiers: SurfaceStiffnessModifiers | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    openings: Annotated[tuple[RectangularOpening, ...], Field(max_length=32)] = Field(
        default=(), exclude_if=lambda v: not v
    )


Element = Annotated[Truss2D | Frame2D | Frame3D | Surface, Field(discriminator="kind")]


class Support(Contract):
    node_id: Identifier
    fixed_dofs: tuple[Dof, ...]
    coordinate_system: Literal["global"] = "global"


class DiaphragmDefinition(Contract):
    plane: Literal["XY"] = "XY"
    reference_node_id: Identifier


class BodyDefinition(Contract):
    reference_node_id: Identifier
    kinematics: Literal["linearized_rigid_body"] = "linearized_rigid_body"


class Constraint(Contract):
    id: Identifier
    kind: Literal["Equal", "Diaphragm", "Body"]
    node_ids: tuple[Identifier, ...]
    dofs: tuple[Dof, ...]
    diaphragm: DiaphragmDefinition | None = Field(default=None, exclude_if=lambda v: v is None)

    body: BodyDefinition | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def diaphragm_kind(self) -> Self:
        if self.diaphragm is not None and self.kind != "Diaphragm":
            raise ValueError("Diaphragm metadata requires a Diaphragm constraint")
        if self.body is not None and self.kind != "Body":
            raise ValueError("Body metadata requires a Body constraint")
        return self


class Pattern(Contract):
    id: Identifier
    name: str
    self_weight_multiplier: Scalar


class NodalLoad(Contract):
    id: Identifier
    kind: Literal["nodal"] = "nodal"
    pattern_id: Identifier
    target_id: Identifier
    coordinate_system: Literal["global"] = "global"
    force: Vector
    moment: Vector


class DistributedLoad(Contract):
    id: Identifier
    kind: Literal["uniform_frame", "body_force", "surface_traction"]
    pattern_id: Identifier
    target_id: Identifier
    coordinate_system: Literal["global", "local"]
    value: Vector


class NormalPressureLoad(Contract):
    """Signed Pa, positive compressive along minus the ordered surface normal."""

    id: Identifier
    kind: Literal["normal_pressure"] = "normal_pressure"
    pattern_id: Identifier
    target_id: Identifier
    coordinate_system: Literal["local"] = "local"
    pressure: Scalar

    @property
    def value(self) -> Vector:
        return (0.0, 0.0, -self.pressure)


class EdgeTractionLoad(Contract):
    """Signed global surface traction Pa on an explicit plane-element edge."""

    id: Identifier
    kind: Literal["edge_traction"] = "edge_traction"
    pattern_id: Identifier
    target_id: Identifier
    coordinate_system: Literal["global"] = "global"
    value: Vector  # Pa; planar Z must be zero, checked with geometry/DOFs
    edge: Annotated[int, Field(ge=0, le=3, strict=True)]  # node i -> node (i+1)%n


Load = Annotated[
    NodalLoad | DistributedLoad | EdgeTractionLoad | NormalPressureLoad,
    Field(discriminator="kind"),
]


class PatternFactor(Contract):
    pattern_id: Identifier
    factor: Scalar


class StaticCase(Contract):
    id: Identifier
    kind: Literal["linear_static"] = "linear_static"
    patterns: Annotated[tuple[PatternFactor, ...], Field(min_length=1)]


class ModalCase(Contract):
    id: Identifier
    kind: Literal["modal"] = "modal"
    mass_source_id: Identifier
    modes: Annotated[int, Field(gt=0, strict=True)]
    method: Literal["Eigen"]


class Excitation(Contract):
    direction: Literal["UX", "UY", "UZ"]
    function_id: Identifier
    scale: Scalar  # m/s²; function ordinate is dimensionless


class SpectrumCase(Contract):
    id: Identifier
    kind: Literal["response_spectrum"] = "response_spectrum"
    modal_case_id: Identifier
    damping: Annotated[float, Field(ge=0, lt=1)]
    modal_combination: Literal["CQC", "SRSS"]
    direction_combination: Literal["SRSS", "ABS"]
    excitations: Annotated[tuple[Excitation, ...], Field(min_length=1)]


class TimeHistoryCase(Contract):
    id: Identifier
    kind: Literal["modal_time_history"] = "modal_time_history"
    modal_case_id: Identifier
    damping: Annotated[float, Field(ge=0, lt=1)]
    time_step: Positive
    steps: Annotated[int, Field(gt=0, strict=True)]
    excitations: Annotated[tuple[Excitation, ...], Field(min_length=1)]


Case = Annotated[
    StaticCase | ModalCase | SpectrumCase | TimeHistoryCase, Field(discriminator="kind")
]


class CaseFactor(Contract):
    case_id: Identifier
    factor: Scalar


class Combination(Contract):
    id: Identifier
    kind: Literal["linear_add", "envelope"]
    cases: Annotated[tuple[CaseFactor, ...], Field(min_length=1)]


class MassSource(Contract):
    id: Identifier
    kind: Literal["mass_source"] = "mass_source"
    element_self_mass: bool
    from_loads: bool
    gravity: Positive
    patterns: tuple[PatternFactor, ...]


class DynamicFunction(Contract):
    id: Identifier
    kind: Literal["response_spectrum", "time_history"]
    damping: Annotated[float, Field(ge=0, lt=1)]
    points: Annotated[tuple[tuple[Scalar, Scalar], ...], Field(min_length=2)]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if any(x < 0 for x, _ in self.points) or any(
            b[0] <= a[0] for a, b in zip(self.points, self.points[1:], strict=False)
        ):
            raise ValueError("FUNCTION_ORDER: coordinates must strictly increase from >= 0")
        if self.kind == "response_spectrum" and any(y < 0 for _, y in self.points):
            raise ValueError("FUNCTION_ORDINATE: spectrum ordinates must be nonnegative")
        return self


class Group(Contract):
    id: Identifier
    name: str
    entity_ids: tuple[Identifier, ...]


class StoryDriftPair(Contract):
    id: Identifier
    top_node_id: Identifier
    bottom_node_id: Identifier


class BuildingStory(Contract):
    id: Identifier
    elevation: Scalar
    reference_node_id: Identifier
    diaphragm_id: Identifier
    origin_xy: tuple[Scalar, Scalar] = (0.0, 0.0)
    drift_pairs: Annotated[tuple[StoryDriftPair, ...], Field(min_length=1, max_length=256)]


class BuildingPier(Contract):
    id: Identifier
    story_id: Identifier
    element_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=2000)]


class BuildingDefinition(Contract):
    id: Identifier
    base_elevation: Scalar
    stories: Annotated[tuple[BuildingStory, ...], Field(min_length=1, max_length=100)]
    piers: Annotated[tuple[BuildingPier, ...], Field(max_length=2000)] = ()

    @model_validator(mode="after")
    def ordered_levels(self) -> Self:
        levels = (self.base_elevation,) + tuple(s.elevation for s in self.stories)
        if any(b <= a for a, b in zip(levels, levels[1:], strict=False)):
            raise ValueError("BUILDING_LEVEL_INVALID: elevations must strictly increase")
        ids = [self.id] + [s.id for s in self.stories] + [p.id for p in self.piers]
        if len(ids) != len(set(ids)):
            raise ValueError("BUILDING_ID_INVALID: duplicate building/story/pier ID")
        return self


class CanonicalModel(Contract):
    building: BuildingDefinition | None = Field(default=None, exclude_if=lambda v: v is None)
    schema_version: Literal["fea-model/1.0"] = "fea-model/1.0"
    dimension: Literal[2, 3]
    units: Units = Units()
    coordinate_system: Coordinates
    gravity: Vector | None = None
    nodes: tuple[Node, ...]
    materials: tuple[Material, ...]
    sections: tuple[Section, ...]
    elements: tuple[Element, ...]
    supports: tuple[Support, ...] = ()
    constraints: tuple[Constraint, ...] = ()
    load_patterns: tuple[Pattern, ...] = ()
    loads: tuple[Load, ...] = ()
    load_cases: tuple[Case, ...] = ()
    load_combinations: tuple[Combination, ...] = ()
    mass_sources: tuple[MassSource, ...] = ()
    functions: tuple[DynamicFunction, ...] = ()
    groups: tuple[Group, ...] = ()
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def dimension_matches_coordinates(self) -> Self:
        expected = ("XY", "Y") if self.dimension == 2 else ("XYZ", "Z")
        if (self.coordinate_system.plane, self.coordinate_system.up_axis) != expected:
            raise ValueError("COORDINATE_SYSTEM: dimension and coordinates disagree")
        if self.dimension == 2 and any(node.coordinates[2] != 0 for node in self.nodes):
            raise ValueError("COORDINATE_SYSTEM: planar nodes require Z=0")
        return self
