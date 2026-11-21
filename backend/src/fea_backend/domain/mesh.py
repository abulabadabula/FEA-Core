"""Explicit planar analysis mesh provenance, quality and separate render topology."""

import json
import math
import sys
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.compilation import (
    CompiledElement,
    CompiledNode,
    CompileSettings,
    DofMap,
    Hash,
)
from fea_backend.domain.contracts import EntityMap
from fea_backend.domain.models import (
    CanonicalModel,
    Contract,
    Frame2D,
    Frame3D,
    Identifier,
    Issue,
    Positive,
    Scalar,
)
from fea_backend.domain.serialization import content_hash, digest

# Leave headroom for squared lengths, cross products and four-vertex sums.
MAX_GEOMETRY_SPAN_M = math.sqrt(sys.float_info.max) / 16


class MeshGenerationSettings(Contract):
    output_topology: Literal["plane3", "plane4"] = "plane4"


class MeshNodeInterpolation(Contract):
    generated_node_id: Identifier
    source_node_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=4)]
    weights: Annotated[tuple[Scalar, ...], Field(min_length=1, max_length=4)]
    basis: Literal["coordinate_provenance_only"] = "coordinate_provenance_only"

    @model_validator(mode="after")
    def partition_of_unity(self) -> Self:
        if (
            len(self.source_node_ids) != len(self.weights)
            or len(set(self.source_node_ids)) != len(self.source_node_ids)
            or any(w <= 0 or w > 1 for w in self.weights)
            or not math.isclose(math.fsum(self.weights), 1, rel_tol=0, abs_tol=1e-12)
        ):
            raise ValueError("Invalid coordinate interpolation weights")
        return self


class MeshGeneratedEntity(Contract):
    generated_id: Identifier
    source_id: Identifier


class MeshMemberSpan(Contract):
    generated_element_id: Identifier
    source_element_id: Identifier
    start_m: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
    end_m: Positive

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.end_m <= self.start_m:
            raise ValueError("Member source span must have positive length")
        return self


class MeshGeneration(Contract):
    version: Literal[
        "structured-rectangle/1", "structured-boundary/1", "structured-cartesian/1"
    ] = "structured-rectangle/1"
    source_model: CanonicalModel
    generated_model: CanonicalModel
    generated_model_hash: Hash
    element_sources: tuple[MeshGeneratedEntity, ...]
    load_sources: tuple[MeshGeneratedEntity, ...]
    node_interpolation: tuple[MeshNodeInterpolation, ...]
    member_spans: tuple[MeshMemberSpan, ...] = Field(default=(), exclude_if=lambda v: not v)
    support_policy: Literal["original_nodes_only"] = "original_nodes_only"
    target_basis: Literal["maximum_generated_cell_edge_m"] = "maximum_generated_cell_edge_m"

    @model_validator(mode="after")
    def member_coverage(self) -> Self:
        original = {
            e.id: e
            for e in self.source_model.elements
            if e.kind in {"frame2d", "truss2d", "frame3d"}
        }
        derived = {
            e.id: e
            for e in self.generated_model.elements
            if e.kind in {"frame2d", "truss2d", "frame3d"}
        }
        spans = {s.generated_element_id: s for s in self.member_spans}
        if len(spans) != len(self.member_spans) or set(spans) != set(derived):
            raise ValueError("Generated member spans must cover each member exactly once")
        points = {n.id: n.coordinates for n in self.source_model.nodes}
        nodes = {n.id: n.coordinates for n in self.generated_model.nodes}
        parents = {e.generated_id: e.source_id for e in self.element_sources}
        if any(not set(e.node_ids) <= set(points) for e in original.values()) or any(
            not set(e.node_ids) <= set(nodes) for e in derived.values()
        ):
            raise ValueError("Member provenance references unknown nodes")
        for source_id, member in original.items():
            a, b = (points[n] for n in member.node_ids)
            length = math.dist(a, b)
            if not math.isfinite(length) or length <= 0:
                raise ValueError("Original member length must be finite and positive")
            chain = sorted(
                (s for s in self.member_spans if s.source_element_id == source_id),
                key=lambda s: s.start_m,
            )
            if not chain or chain[0].start_m != 0 or chain[-1].end_m != length:
                raise ValueError("Member spans must cover the full original length")
            previous = 0.0
            previous_node = member.node_ids[0]
            for index, span in enumerate(chain):
                child = derived[span.generated_element_id]
                if (
                    parents.get(child.id) != source_id
                    or child.kind != member.kind
                    or child.section_id != member.section_id
                    or child.formulation != member.formulation
                    or span.start_m != previous
                    or child.node_ids[0] != previous_node
                    or span.end_m > length
                ):
                    raise ValueError("Generated member identity or contiguous span is inconsistent")
                if (
                    isinstance(child, (Frame2D, Frame3D))
                    and isinstance(member, (Frame2D, Frame3D))
                    and (
                        child.releases_i != (member.releases_i if index == 0 else ())
                        or child.releases_j
                        != (member.releases_j if index == len(chain) - 1 else ())
                    )
                ):
                    raise ValueError("Generated releases must preserve original outer ends only")
                if child.model_dump(
                    exclude={"id", "node_ids", "releases_i", "releases_j"}
                ) != member.model_dump(exclude={"id", "node_ids", "releases_i", "releases_j"}):
                    raise ValueError("Generated members must preserve all physical properties")
                for node_id, station in zip(
                    child.node_ids, (span.start_m, span.end_m), strict=True
                ):
                    expected = tuple(a[k] + (b[k] - a[k]) * (station / length) for k in range(3))
                    if math.dist(nodes[node_id], expected) > max(1e-12 * length, 1e-12):
                        raise ValueError("Generated member station differs from source geometry")
                previous, previous_node = span.end_m, child.node_ids[1]
            if previous_node != member.node_ids[1]:
                raise ValueError("Generated member must retain original final node")
        if {s.source_element_id for s in self.member_spans} != set(original):
            raise ValueError("Generated member spans reference unknown original members")
        return self


class MeshSettings(Contract):
    generator: Literal["explicit", "generate"] = "explicit"
    generator_version: Annotated[str, Field(min_length=1, max_length=64)] = "explicit-planar/1"
    seed: Annotated[int, Field(strict=True, ge=0, le=2147483647)] = 0
    target_size_m: Positive | None = None
    generation: MeshGenerationSettings | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    absolute_tolerance_m: Annotated[float, Field(strict=True, ge=1e-15, le=1)] = 1e-12
    relative_tolerance: Annotated[float, Field(strict=True, gt=0, le=1e-4)] = 1e-10
    minimum_scaled_jacobian: Annotated[float, Field(strict=True, gt=0, le=0.1)] = 1e-10
    maximum_aspect_ratio: Annotated[float, Field(strict=True, ge=1, le=1e6)] = 1000.0
    max_nodes: Annotated[int, Field(strict=True, ge=1, le=5000)] = 5000
    max_elements: Annotated[int, Field(strict=True, ge=1, le=5000)] = 5000
    topology_check_budget: Annotated[int, Field(strict=True, ge=1, le=1000000)] = 1000000


class MeshRequest(Contract):
    model: CanonicalModel
    revision_id: UUID
    settings: MeshSettings = MeshSettings()


class MeshCellQuality(Contract):
    source_entity_id: Identifier
    analysis_entity_id: Identifier
    area_m2: Positive
    minimum_edge_m: Positive
    maximum_edge_m: Positive
    aspect_ratio: Positive
    minimum_scaled_jacobian: Scalar
    jacobian_basis: Literal["min_detJ_over_Lmax_squared"] = "min_detJ_over_Lmax_squared"
    aspect_basis: Literal["max_Lmax_over_Lmin_and_Lmax_squared_over_area"] = (
        "max_Lmax_over_Lmin_and_Lmax_squared_over_area"
    )


class MeshQualityReport(Contract):
    version: Literal["mesh-quality/1"] = "mesh-quality/1"
    revision_id: UUID
    revision_hash: Hash
    cache_key: Hash
    generator_version: str
    implementation_hash: Hash
    effective_tolerance_m: Positive
    issues: Annotated[tuple[Issue, ...], Field(max_length=1000)] = ()
    cells: tuple[MeshCellQuality, ...] = ()
    connected_components: tuple[tuple[Identifier, ...], ...] = ()
    topology_complete: bool
    passed: bool
    analysis_ready: Literal[False] = False
    stability_checked: Literal[False] = False

    @model_validator(mode="after")
    def status_matches(self) -> Self:
        if self.passed != (
            self.topology_complete and not any(i.severity == "error" for i in self.issues)
        ):
            raise ValueError("Mesh quality status differs from actual diagnostics")
        return self


class MeshEdge(Contract):
    edge_id: Identifier
    node_ids: tuple[Identifier, Identifier]  # analysis node IDs, never render IDs
    plane_element_ids: tuple[Identifier, ...] = ()
    member_element_ids: tuple[Identifier, ...] = ()


class RenderFacet(Contract):
    render_id: Identifier
    analysis_element_id: Identifier
    source_entity_id: Identifier
    analysis_node_ids: tuple[Identifier, Identifier, Identifier]
    rendering_only: Literal[True] = True


class RenderMember(Contract):
    render_id: Identifier
    analysis_element_id: Identifier
    source_entity_id: Identifier
    analysis_node_ids: tuple[Identifier, Identifier]
    rendering_only: Literal[True] = True


class MeshSourceMap(Contract):
    source_entity_id: Identifier
    entity_kind: Literal["node", "element"]
    analysis_entity_ids: tuple[Identifier, ...]
    analysis_node_ids: tuple[Identifier, ...]
    render_entity_ids: tuple[Identifier, ...] = ()


class MeshNodeOwners(Contract):
    analysis_node_id: Identifier
    source_node_id: Identifier | None
    source_element_ids: tuple[Identifier, ...]
    analysis_element_ids: tuple[Identifier, ...]


class AnalysisMesh(Contract):
    schema_version: Literal["fea-analysis-mesh/1.0"] = "fea-analysis-mesh/1.0"
    revision_id: UUID
    revision_hash: Hash
    geometry_hash: Hash
    compiled_hash: Hash
    cache_key: Hash
    mesh_hash: Hash
    generator_version: str
    implementation_hash: Hash
    seed_effect: Literal["not_used_for_explicit_mesh", "not_used_for_structured_mesh"] = (
        "not_used_for_explicit_mesh"
    )
    generation: MeshGeneration | None = Field(default=None, exclude_if=lambda value: value is None)
    settings: MeshSettings
    compiler_settings: CompileSettings
    dof_map: DofMap
    nodes: tuple[CompiledNode, ...]
    elements: tuple[CompiledElement, ...]
    entity_map: tuple[EntityMap, ...]
    source_map: tuple[MeshSourceMap, ...]
    node_owners: tuple[MeshNodeOwners, ...]
    edges: tuple[MeshEdge, ...]
    render_facets: tuple[RenderFacet, ...]
    render_members: tuple[RenderMember, ...] = ()
    quality: MeshQualityReport

    @model_validator(mode="after")
    def mesh_mapping_matches(self) -> Self:
        expected_hash = digest(
            json.dumps(
                self.model_dump(mode="json", exclude={"mesh_hash"}),
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode()
        )
        if self.mesh_hash != expected_hash:
            raise ValueError("Mesh content hash is invalid")
        node_ids = {n.analysis_id for n in self.nodes}
        element_ids = {e.analysis_id for e in self.elements}
        render_topology: tuple[RenderFacet | RenderMember, ...] = (
            *self.render_facets,
            *self.render_members,
        )
        render_ids = {r.render_id for r in render_topology}
        if (
            not self.quality.passed
            or (
                self.quality.revision_id,
                self.quality.revision_hash,
                self.quality.cache_key,
                self.quality.implementation_hash,
            )
            != (self.revision_id, self.revision_hash, self.cache_key, self.implementation_hash)
            or len(node_ids) != len(self.nodes)
            or len(element_ids) != len(self.elements)
            or len(render_ids) != len(self.render_facets) + len(self.render_members)
            or node_ids & element_ids
            or (node_ids | element_ids) & render_ids
            or any(
                r.analysis_element_id not in element_ids or not set(r.analysis_node_ids) <= node_ids
                for r in self.render_facets
            )
            or any(
                not set(e.node_ids) <= node_ids
                or not set(e.plane_element_ids + e.member_element_ids) <= element_ids
                for e in self.edges
            )
            or {m.analysis_entity_id for m in self.entity_map} != node_ids | element_ids
            or any(
                not set(m.analysis_entity_ids) <= node_ids | element_ids
                or not set(m.analysis_node_ids) <= node_ids
                or not set(m.render_entity_ids) <= render_ids
                for m in self.source_map
            )
            or {m.analysis_node_id for m in self.node_owners} != node_ids
        ):
            raise ValueError("Mesh/source/render mapping is inconsistent")
        node_lookup = {n.analysis_id: n for n in self.nodes}
        element_lookup = {e.analysis_id: e for e in self.elements}
        parent = {e.source_id: e.source_id for e in self.elements}
        original_nodes = {n.source_id for n in self.nodes}
        if self.generation is not None:
            generated = self.generation
            parent = {e.generated_id: e.source_id for e in generated.element_sources}
            source_nodes = {n.id: n.coordinates for n in generated.source_model.nodes}
            original_nodes = set(source_nodes)
            interpolation = {n.generated_node_id: n for n in generated.node_interpolation}
            derived_nodes = {n.id: n.coordinates for n in generated.generated_model.nodes}
            load_map = {v.generated_id: v.source_id for v in generated.load_sources}
            if (
                self.settings.generator != "generate"
                or self.generator_version != generated.version
                or self.seed_effect != "not_used_for_structured_mesh"
                or content_hash(generated.source_model) != self.revision_hash
                or content_hash(generated.generated_model) != generated.generated_model_hash
                or len(parent) != len(generated.element_sources)
                or set(parent) != {e.id for e in generated.generated_model.elements}
                or set(parent) != {e.source_id for e in self.elements}
                or set(parent.values()) != {e.id for e in generated.source_model.elements}
                or len(interpolation) != len(generated.node_interpolation)
                or set(interpolation) != set(derived_nodes)
                or set(derived_nodes) != {n.source_id for n in self.nodes}
                or not original_nodes <= set(derived_nodes)
                or len(load_map) != len(generated.load_sources)
                or set(load_map) != {v.id for v in generated.generated_model.loads}
                or set(load_map.values()) != {v.id for v in generated.source_model.loads}
                or generated.source_model.supports != generated.generated_model.supports
                or generated.source_model.model_dump(
                    exclude={"nodes", "elements", "loads", "building", "groups"}
                )
                != generated.generated_model.model_dump(
                    exclude={"nodes", "elements", "loads", "building", "groups"}
                )
                or {(m.entity_kind, m.source_entity_id) for m in self.source_map}
                != (
                    {("node", n) for n in original_nodes}
                    | {("element", e.id) for e in generated.source_model.elements}
                )
            ):
                raise ValueError("Generated mesh provenance is inconsistent")
            descendants: dict[str, list[str]] = {}
            for entry in generated.element_sources:
                descendants.setdefault(entry.source_id, []).append(entry.generated_id)
            expected_groups = tuple(
                g.model_copy(
                    update=dict(
                        entity_ids=tuple(c for n in g.entity_ids for c in descendants.get(n, []))
                        + tuple(n for n in g.entity_ids if n in original_nodes)
                    )
                )
                for g in generated.source_model.groups
            )
            expected_building = generated.source_model.building
            if expected_building is not None:
                expected_building = expected_building.model_copy(
                    update=dict(
                        piers=tuple(
                            p.model_copy(
                                update=dict(
                                    element_ids=tuple(
                                        c for n in p.element_ids for c in descendants.get(n, [])
                                    )
                                )
                            )
                            for p in expected_building.piers
                        )
                    )
                )
            if self.generator_version != "structured-cartesian/1":
                expected_groups = generated.source_model.groups
                expected_building = generated.source_model.building
            if (
                generated.generated_model.groups != expected_groups
                or generated.generated_model.building != expected_building
            ):
                raise ValueError("Generated group/pier references differ from source descendants")
            for node_id, row in interpolation.items():
                if not set(row.source_node_ids) <= original_nodes:
                    raise ValueError("Generated node references unknown source nodes")
                if node_id in original_nodes and (
                    row.source_node_ids != (node_id,)
                    or row.weights != (1.0,)
                    or derived_nodes[node_id] != source_nodes[node_id]
                ):
                    raise ValueError("Original node identity must remain unchanged")
                origin = source_nodes[row.source_node_ids[0]]
                expected = tuple(
                    origin[k]
                    + math.fsum(
                        w * (source_nodes[n][k] - origin[k])
                        for n, w in zip(row.source_node_ids, row.weights, strict=True)
                    )
                    for k in range(3)
                )
                if any(
                    abs(a - b) > self.quality.effective_tolerance_m
                    for a, b in zip(expected, derived_nodes[node_id], strict=True)
                ):
                    raise ValueError("Generated node coordinate differs from provenance")
            if any(n.coordinates != derived_nodes[n.source_id] for n in self.nodes):
                raise ValueError("Compiled mesh differs from generated nodes")
        elif self.settings.generator != "explicit":
            raise ValueError("Generated mesh requires provenance")
        if tuple(n.solver_index for n in self.nodes) != tuple(range(len(self.nodes))) or tuple(
            e.solver_index for e in self.elements
        ) != tuple(range(len(self.elements))):
            raise ValueError("Mesh solver indices are inconsistent")
        for element in self.elements:
            if any(i < 0 or i >= len(self.nodes) for i in element.node_indices):
                raise ValueError("Mesh node index is invalid")
        for facet in self.render_facets:
            element = element_lookup[facet.analysis_element_id]
            if facet.source_entity_id != parent[element.source_id] or not set(
                facet.analysis_node_ids
            ) <= {self.nodes[i].analysis_id for i in element.node_indices}:
                raise ValueError("Render facet differs from its analysis/source element")
        for line in self.render_members:
            member = element_lookup.get(line.analysis_element_id)
            if (
                member is None
                or member.kind not in {"frame2d", "truss2d", "frame3d"}
                or line.source_entity_id != parent[member.source_id]
                or line.analysis_node_ids
                != tuple(self.nodes[i].analysis_id for i in member.node_indices)
            ):
                raise ValueError("Render member differs from its analysis/source element")
        for owner in self.node_owners:
            if (
                owner.source_node_id
                != (
                    node_lookup[owner.analysis_node_id].source_id
                    if node_lookup[owner.analysis_node_id].source_id in original_nodes
                    else None
                )
                or not set(owner.analysis_element_ids) <= element_ids
                or tuple(
                    sorted(
                        {parent[element_lookup[e].source_id] for e in owner.analysis_element_ids}
                    )
                )
                != owner.source_element_ids
            ):
                raise ValueError("Reverse mesh source mapping is inconsistent")
        return self


class MeshBuildResult(Contract):
    quality: MeshQualityReport
    mesh: AnalysisMesh | None = None

    @model_validator(mode="after")
    def mesh_requires_passed_quality(self) -> Self:
        if (
            (self.mesh is not None) != self.quality.passed
            or self.mesh is not None
            and self.mesh.quality != self.quality
        ):
            raise ValueError("Mesh existence and quality report differ")
        return self


class PublishedMesh(Contract):
    revision_id: UUID
    revision_hash: Hash
    mesh_hash: Hash
    cache_key: Hash
    nodes: int
    elements: int
    render_facets: int
    render_members: int
    artifact: ArtifactDescriptor
    quality: MeshQualityReport


class MeshProfileCapabilities(Contract):
    generator: Literal["explicit", "generate"]
    generator_version: Literal[
        "explicit-planar/1",
        "structured-rectangle/1",
        "structured-boundary/1",
        "structured-cartesian/1",
    ]
    source_domain: Literal[
        "explicit_planar_mesh", "axis_aligned_rectangles", "cartesian_rectangles"
    ]
    topologies: tuple[Literal["plane3", "plane4"], ...] = ("plane3", "plane4")
    member_kinds: tuple[Literal["frame2d", "truss2d", "frame3d"], ...]
    member_placement: Literal["explicit_compatible", "region_boundary", "unsupported"]
    subdivides_members: bool
    requires_compilable_source_mesh: bool
    target_size_required: bool
    rectangular_openings: bool = False
    dimensions: tuple[Literal[2, 3], ...] = (2,)


MESH_PROFILES = (
    MeshProfileCapabilities(
        generator="explicit",
        generator_version="explicit-planar/1",
        source_domain="explicit_planar_mesh",
        member_kinds=("frame2d", "truss2d"),
        member_placement="explicit_compatible",
        subdivides_members=False,
        requires_compilable_source_mesh=True,
        target_size_required=False,
    ),
    MeshProfileCapabilities(
        generator="generate",
        generator_version="structured-rectangle/1",
        source_domain="axis_aligned_rectangles",
        member_kinds=(),
        member_placement="unsupported",
        subdivides_members=False,
        requires_compilable_source_mesh=True,
        target_size_required=True,
    ),
    MeshProfileCapabilities(
        generator="generate",
        generator_version="structured-boundary/1",
        source_domain="axis_aligned_rectangles",
        member_kinds=("frame2d", "truss2d"),
        member_placement="region_boundary",
        subdivides_members=True,
        requires_compilable_source_mesh=False,
        target_size_required=True,
    ),
    MeshProfileCapabilities(
        generator="generate",
        generator_version="structured-cartesian/1",
        source_domain="cartesian_rectangles",
        topologies=("plane4",),
        member_kinds=("frame2d", "truss2d", "frame3d"),
        member_placement="region_boundary",
        subdivides_members=True,
        requires_compilable_source_mesh=False,
        target_size_required=True,
        rectangular_openings=True,
        dimensions=(2, 3),
    ),
)


class MeshCapabilities(Contract):
    profiles: tuple[MeshProfileCapabilities, ...] = Field(
        default=(),
        exclude_if=lambda value: not value,
        description="Per-profile requirements; empty for historical responses without discovery.",
    )
    maximum_geometry_span_m: Positive = MAX_GEOMETRY_SPAN_M
    # Legacy fields describe explicit validation and the default rectangle generator.
    boundary_generation_version: Literal["structured-boundary/1"] = "structured-boundary/1"
    boundary_generation_members: Literal[True] = True
    boundary_generation_requires_compilable_source_mesh: Literal[False] = False
    frozen_plan_references: Literal[True] = True
    frozen_plan_engines: tuple[
        Literal["native-plane-2d", "native-shell-3d", "native-connected-3d"], ...
    ] = ("native-plane-2d", "native-shell-3d", "native-connected-3d")
    generator: Literal["explicit"] = "explicit"
    generator_version: Literal["explicit-planar/1"] = "explicit-planar/1"
    implementation_hash: Hash
    topologies: tuple[Literal["plane3", "plane4"], ...] = ("plane3", "plane4")
    automatic_generation: bool = True
    generation_version: Literal["structured-rectangle/1"] = "structured-rectangle/1"
    generation_domain: Literal["axis_aligned_rectangles"] = "axis_aligned_rectangles"
    generation_boundary_members: Literal[False] = False
    generated_support_policy: Literal["original_nodes_only"] = "original_nodes_only"
    holes: Literal[False] = False
    concave_single_cells: Literal[False] = False
    concave_explicit_unions: Literal[True] = True
    embedded_members: Literal[False] = False
    boundary_members: Literal[True] = True
    automatic_node_merging: Literal[False] = False
    requires_compilable_revision: Literal[True] = True
    maximum_artifact_bytes: Literal[8388608] = 8388608
