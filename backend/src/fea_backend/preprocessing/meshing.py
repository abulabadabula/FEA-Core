"""Strict bounded explicit planar mesh validation. No remeshing, solver or rendering input."""

import bisect
import json
import math
from collections import defaultdict
from itertools import product
from pathlib import Path

from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.mesh import (
    MAX_GEOMETRY_SPAN_M,
    AnalysisMesh,
    MeshBuildResult,
    MeshCellQuality,
    MeshEdge,
    MeshNodeOwners,
    MeshQualityReport,
    MeshRequest,
    MeshSourceMap,
    RenderFacet,
    RenderMember,
)
from fea_backend.domain.models import CanonicalModel, Issue, Vector
from fea_backend.domain.serialization import canonical_bytes, content_hash, digest
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.geometry import (
    norm,
    plane_jacobians,
    point_on_segment,
    segment_crossing,
    sub,
)

VERSION = "explicit-planar/1"
MAX_BYTES = 8 * 1024 * 1024


def encoded(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def implementation_hash() -> str:
    root = Path(__file__).resolve().parents[1]
    names = (
        "preprocessing/meshing.py",
        "preprocessing/mesh_generation.py",
        "preprocessing/mesh_boundary.py",
        "preprocessing/mesh_assembly.py",
        "preprocessing/mesh_cartesian.py",
        "preprocessing/mesh_cartesian_validation.py",
        "preprocessing/mesh_explicit_assembly.py",
        "preprocessing/compiler.py",
        "preprocessing/geometry.py",
        "preprocessing/validation.py",
        "domain/mesh.py",
        "domain/compilation.py",
        "domain/models.py",
        "domain/contracts.py",
        "domain/serialization.py",
    )
    return digest(b"".join(n.encode() + b"\0" + (root / n).read_bytes() + b"\0" for n in names))


def mesh_hash(mesh: AnalysisMesh) -> str:
    return digest(encoded(mesh.model_dump(mode="json", exclude={"mesh_hash"})))


class _Stop(Exception):
    pass


def _edge_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a < b else (b, a)


def _inside(point: Vector, polygon: tuple[Vector, ...], tolerance: float) -> bool:
    for a, b in zip(polygon, (*polygon[1:], polygon[0]), strict=True):
        dx, dy = b[0] - a[0], b[1] - a[1]
        if dx * (point[1] - a[1]) - dy * (point[0] - a[0]) <= tolerance * math.hypot(dx, dy):
            return False
    return True


def _overlap(a: tuple[Vector, ...], b: tuple[Vector, ...], tolerance: float) -> bool:
    origin = a[0]
    for polygon in (a, b):
        for p, q in zip(polygon, (*polygon[1:], polygon[0]), strict=True):
            dx, dy = q[0] - p[0], q[1] - p[1]
            length = math.hypot(dx, dy)
            if length == 0:
                return True
            axis = (-dy / length, dx / length)
            first = [(v[0] - origin[0]) * axis[0] + (v[1] - origin[1]) * axis[1] for v in a]
            second = [(v[0] - origin[0]) * axis[0] + (v[1] - origin[1]) * axis[1] for v in b]
            if min(max(first), max(second)) - max(min(first), min(second)) <= tolerance:
                return False
    return True


def build_mesh(request: MeshRequest) -> MeshBuildResult:
    request = MeshRequest.model_validate_json(request.model_dump_json())
    source = CanonicalModel.model_validate(json.loads(canonical_bytes(request.model))["model"])
    settings = request.settings
    revision_hash = content_hash(source)
    code_hash = implementation_hash()
    geometry_hash = digest(
        encoded(
            dict(
                nodes=sorted(
                    (n.model_dump(mode="json") for n in source.nodes), key=lambda n: n["id"]
                ),
                elements=sorted(
                    (e.model_dump(mode="json") for e in source.elements), key=lambda e: e["id"]
                ),
            )
        )
    )
    cache = digest(
        encoded(
            dict(
                revision_id=str(request.revision_id),
                revision_hash=revision_hash,
                geometry_hash=geometry_hash,
                settings=settings.model_dump(mode="json"),
                implementation_hash=code_hash,
            )
        )
    )
    nodes = {n.id: n.coordinates for n in source.nodes}
    extent = max(
        (max(p[i] for p in nodes.values()) - min(p[i] for p in nodes.values()) for i in range(3)),
        default=0,
    )
    magnitude = max((abs(v) for p in nodes.values() for v in p), default=0)
    tolerance = max(
        settings.absolute_tolerance_m,
        settings.relative_tolerance * min(extent, MAX_GEOMETRY_SPAN_M),
        8 * math.ulp(magnitude),
    )
    issues: list[Issue] = []
    metrics: list[MeshCellQuality] = []
    components: list[tuple[str, ...]] = []
    complete = False
    used = 0

    def issue(
        code: str, entities: tuple[str, ...], message: str, pointer: str = "/elements"
    ) -> None:
        if len(issues) >= 999:
            raise _Stop()
        issues.append(
            Issue(
                code=code, entity_ids=entities, message=message, pointer=pointer, stage="geometry"
            )
        )

    def tick() -> None:
        nonlocal used
        used += 1
        if used > settings.topology_check_budget:
            issue(
                "MESH_TOPOLOGY_BUDGET",
                (),
                "Topology validation budget exhausted; no mesh certified",
            )
            raise _Stop()

    def quality() -> MeshQualityReport:
        report = MeshQualityReport(
            revision_id=request.revision_id,
            revision_hash=revision_hash,
            cache_key=cache,
            generator_version=settings.generator_version,
            implementation_hash=code_hash,
            effective_tolerance_m=tolerance,
            issues=tuple(sorted(issues, key=lambda i: (i.code, i.entity_ids, i.pointer))),
            cells=tuple(metrics),
            connected_components=tuple(components),
            topology_complete=complete,
            passed=complete and not issues,
        )
        return report

    def result() -> MeshBuildResult:
        return MeshBuildResult(quality=quality())

    if not math.isfinite(extent) or extent > MAX_GEOMETRY_SPAN_M:
        extremes = (
            tuple(
                sorted(
                    {
                        key
                        for axis in range(3)
                        for key in (
                            min(nodes, key=lambda n: nodes[n][axis]),
                            max(nodes, key=lambda n: nodes[n][axis]),
                        )
                    }
                )
            )
            if nodes
            else ()
        )
        issue(
            "MESH_NUMERIC_RANGE",
            extremes,
            "Coordinate span exceeds the float64 geometry range; no mesh certified",
            "/nodes",
        )
        return result()

    if (
        any(e.kind == "surface" and e.openings for e in source.elements)
        and settings.generator_version != "structured-cartesian/1"
    ):
        issue(
            "MESH_REQUIRED",
            (),
            "Openings require structured-cartesian/1; legacy profiles cannot ignore voids",
        )
        return result()
    if settings.generator == "generate":
        from fea_backend.preprocessing.mesh_generation import generate_mesh

        return generate_mesh(request.model_copy(update={"model": source}), quality(), geometry_hash)
    if settings.generator_version == "explicit-cartesian/1":
        from fea_backend.preprocessing.mesh_cartesian_validation import validate_cartesian

        return validate_cartesian(request, quality(), geometry_hash)
    if (
        settings.generator != "explicit"
        or settings.generator_version != VERSION
        or settings.target_size_m is not None
        or settings.generation is not None
    ):
        issue(
            "UNSUPPORTED_FEATURE",
            (),
            "Only explicit-planar/1 validation is available; "
            "generation/target sizes are not enabled",
        )
        return result()
    if (
        source.dimension != 2
        or not source.elements
        or not any(e.kind == "surface" for e in source.elements)
        or any(e.kind not in {"surface", "frame2d", "truss2d"} for e in source.elements)
    ):
        issue(
            "UNSUPPORTED_FEATURE",
            (),
            "Explicit planar mesh requires CST/Q4 with optional frame2d/truss2d",
        )
        return result()
    if len(nodes) > settings.max_nodes or len(source.elements) > settings.max_elements:
        issue("MESH_RESOURCE_LIMIT", (), "Explicit mesh node/element budget exceeded")
        return result()
    # M07 remains the source of reference/physics/compiler mapping; use a scale-aware
    # area threshold, then apply stricter per-cell dimensionless quality below.
    lengths = [
        norm(sub(nodes[e.node_ids[i]], nodes[e.node_ids[(i + 1) % len(e.node_ids)]]))
        for e in source.elements
        if all(n in nodes for n in e.node_ids)
        for i in range(len(e.node_ids))
    ]
    reference_length = min((v for v in lengths if v > 0), default=tolerance)
    compiler = CompileSettings(
        length_tolerance=min(tolerance, 1.0),
        jacobian_tolerance=max(
            1e-30, min(1e4, settings.minimum_scaled_jacobian * reference_length**2)
        ),
        max_nodes=settings.max_nodes,
        max_elements=settings.max_elements,
        topology_check_budget=settings.topology_check_budget,
    )
    compiled = compile_model(
        source,
        CompileRequest(
            revision_id=request.revision_id, revision_hash=revision_hash, settings=compiler
        ),
    )
    if compiled.model is None:
        issues.extend(compiled.report.issues[:999])
        return result()
    model = compiled.model
    strict = {
        "COINCIDENT_NODES",
        "UNUSED_NODE",
        "DUPLICATE_ELEMENT",
        "UNCONNECTED_MEMBER_INTERSECTION",
        "NODE_ON_MEMBER_INTERIOR",
        "TOPOLOGY_CHECK_LIMIT",
    }
    for entry in compiled.report.issues:
        if entry.code in strict:
            if len(issues) >= 998:
                issue("MESH_ISSUE_LIMIT", (), "Diagnostic limit exceeded; no mesh certified")
                return result()
            issue("MESH_" + entry.code, tuple(entry.entity_ids), entry.message, entry.pointer)
    if issues:
        return result()
    source_elements = {e.id: e for e in source.elements}
    by_source = {e.source_id: e for e in model.elements}
    surfaces = [e for e in sorted(source.elements, key=lambda e: e.id) if e.kind == "surface"]
    members = [
        e for e in sorted(source.elements, key=lambda e: e.id) if e.kind in {"frame2d", "truss2d"}
    ]
    polygons = {e.id: tuple(nodes[n] for n in e.node_ids) for e in surfaces}
    plane_edges: dict[tuple[str, str], list[tuple[str, str, str]]] = defaultdict(list)
    member_edges: dict[tuple[str, str], list[str]] = defaultdict(list)
    node_elements: dict[str, list[str]] = defaultdict(list)
    adjacency: dict[str, set[str]] = {e.id: set() for e in source.elements}
    for e in source.elements:
        for n in e.node_ids:
            node_elements[n].append(e.id)
    try:
        bins: dict[tuple[int, ...], list[str]] = defaultdict(list)
        for name, p in sorted(nodes.items()):
            grid_key = tuple(math.floor(v / tolerance) for v in p)
            for offset in product((-1, 0, 1), repeat=3):
                for other_id in bins.get(
                    tuple(a + b for a, b in zip(grid_key, offset, strict=True)), ()
                ):
                    tick()
                    if norm(sub(p, nodes[other_id])) <= tolerance:
                        issue(
                            "MESH_COINCIDENT_IDS",
                            (other_id, name),
                            "Coincident source IDs remain distinct; explicit repair is required",
                            "/nodes",
                        )
            bins[grid_key].append(name)
        for e in surfaces:
            polygon = polygons[e.id]
            lengths = [
                norm(sub(p, q)) for p, q in zip(polygon, (*polygon[1:], polygon[0]), strict=True)
            ]
            longest, shortest = max(lengths), min(lengths)
            scaled = tuple(
                (q[0] / longest, q[1] / longest, q[2] / longest)
                for q in (sub(p, polygon[0]) for p in polygon)
            )
            normalized_area = (
                sum(
                    p[0] * q[1] - q[0] * p[1]
                    for p, q in zip(scaled, (*scaled[1:], scaled[0]), strict=True)
                )
                / 2
            )
            minimum_j = min(plane_jacobians(scaled))
            area = normalized_area * longest**2
            aspect = max(longest / shortest, 1 / normalized_area)
            metrics.append(
                MeshCellQuality(
                    source_entity_id=e.id,
                    analysis_entity_id=by_source[e.id].analysis_id,
                    area_m2=area,
                    minimum_edge_m=shortest,
                    maximum_edge_m=longest,
                    aspect_ratio=aspect,
                    minimum_scaled_jacobian=minimum_j,
                )
            )
            if (
                shortest <= tolerance
                or minimum_j < settings.minimum_scaled_jacobian
                or aspect > settings.maximum_aspect_ratio
            ):
                issue(
                    "MESH_CELL_QUALITY",
                    (e.id,),
                    "Edge length, normalized Jacobian or edge/area aspect "
                    "metric exceeds declared quality policy",
                )
            for first_id, second_id in zip(
                e.node_ids, (*e.node_ids[1:], e.node_ids[0]), strict=True
            ):
                plane_edges[_edge_key(first_id, second_id)].append((e.id, first_id, second_id))
        for e in members:
            member_edges[_edge_key(e.node_ids[0], e.node_ids[1])].append(e.id)
        for _key, owners in sorted(plane_edges.items()):
            if len(owners) > 2:
                issue(
                    "MESH_NONMANIFOLD_EDGE",
                    tuple(o[0] for o in owners),
                    "More than two cells own one edge",
                )
            elif len(owners) == 2 and owners[0][1:] == owners[1][1:]:
                issue(
                    "MESH_EDGE_ORIENTATION",
                    tuple(o[0] for o in owners),
                    "Shared oriented edges must be opposite",
                )
        ordered_nodes = sorted((p[0], name) for name, p in nodes.items())
        xs = [p[0] for p in ordered_nodes]
        # Every source node on a plane/member edge must be an actual end node.
        all_edges = set(plane_edges) | set(member_edges)
        for key in sorted(all_edges):
            a, b = (nodes[n] for n in key)
            lo = bisect.bisect_left(xs, min(a[0], b[0]) - tolerance)
            hi = bisect.bisect_right(xs, max(a[0], b[0]) + tolerance)
            for _, name in ordered_nodes[lo:hi]:
                tick()
                p = nodes[name]
                if (
                    name not in key
                    and min(a[1], b[1]) - tolerance <= p[1] <= max(a[1], b[1]) + tolerance
                    and point_on_segment(p, a, b, tolerance)
                ):
                    source_owners = tuple(o[0] for o in plane_edges.get(key, ())) + tuple(
                        member_edges.get(key, ())
                    )
                    issue(
                        "MESH_HANGING_NODE",
                        (*source_owners, name),
                        "Node lies on an unsplit FE edge/member; topology is not conforming",
                    )
        boxes = {
            e.id: (
                min(p[0] for p in polygons[e.id]),
                max(p[0] for p in polygons[e.id]),
                min(p[1] for p in polygons[e.id]),
                max(p[1] for p in polygons[e.id]),
            )
            for e in surfaces
        }
        ordered = sorted(surfaces, key=lambda e: (boxes[e.id][0], e.id))
        for i, e in enumerate(ordered):
            bounds = boxes[e.id]
            for other_surface in ordered[i + 1 :]:
                ob = boxes[other_surface.id]
                if ob[0] > bounds[1] + tolerance:
                    break
                tick()
                if ob[2] > bounds[3] + tolerance or ob[3] < bounds[2] - tolerance:
                    continue
                if _overlap(polygons[e.id], polygons[other_surface.id], tolerance):
                    issue(
                        "MESH_OVERLAPPING_CELLS",
                        (e.id, other_surface.id),
                        "Positive-area cell overlap is unsupported",
                    )
            lo = bisect.bisect_left(xs, bounds[0] - tolerance)
            hi = bisect.bisect_right(xs, bounds[1] + tolerance)
            for _, name in ordered_nodes[lo:hi]:
                tick()
                if (
                    name not in e.node_ids
                    and bounds[2] < nodes[name][1] < bounds[3]
                    and _inside(nodes[name], polygons[e.id], tolerance)
                ):
                    issue(
                        "MESH_NODE_IN_CELL",
                        (e.id, name),
                        "Source node lies inside an unsplit FE cell",
                    )
            for member in members:
                tick()
                key = _edge_key(member.node_ids[0], member.node_ids[1])
                if key in plane_edges:
                    continue
                a, b = (nodes[n] for n in member.node_ids)
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)
                crossing = _inside(mid, polygons[e.id], tolerance) or any(
                    segment_crossing(a, b, p, q, tolerance)
                    for p, q in zip(
                        polygons[e.id], (*polygons[e.id][1:], polygons[e.id][0]), strict=True
                    )
                )
                if crossing:
                    issue(
                        "MESH_EMBEDDED_MEMBER_UNSUPPORTED",
                        (e.id, member.id),
                        "Embedded/crossing members require an explicit compatible interface; "
                        "only matching edges or exterior anchors are supported",
                    )
        # Surface boundary graph: each connected area component has one loop.
        surface_graph: dict[str, set[str]] = {e.id: set() for e in surfaces}
        for owners in plane_edges.values():
            if len(owners) == 2:
                left_id, right_id = owners[0][0], owners[1][0]
                surface_graph[left_id].add(right_id)
                surface_graph[right_id].add(left_id)
        pending = set(surface_graph)
        while pending:
            stack = [min(pending)]
            group = set()
            while stack:
                n = stack.pop()
                if n in group:
                    continue
                group.add(n)
                pending.discard(n)
                stack.extend(surface_graph[n] - group)
            boundary: dict[str, set[str]] = defaultdict(set)
            for (start_id, end_id), owners in plane_edges.items():
                tick()
                if len(owners) == 1 and owners[0][0] in group:
                    boundary[start_id].add(end_id)
                    boundary[end_id].add(start_id)
            if any(len(v) != 2 for v in boundary.values()):
                issue(
                    "MESH_NONMANIFOLD_BOUNDARY",
                    tuple(sorted(group)),
                    "Surface boundary must be a union of closed simple loops",
                )
            remaining = set(boundary)
            loops = 0
            while remaining:
                loops += 1
                stack = [min(remaining)]
                while stack:
                    n = stack.pop()
                    if n not in remaining:
                        continue
                    remaining.remove(n)
                    stack.extend(boundary[n] & remaining)
            if loops != 1:
                issue(
                    "MESH_HOLES_UNSUPPORTED",
                    tuple(sorted(group)),
                    "Explicit area components with holes are not enabled in this substage",
                )
        for incident in node_elements.values():
            for entity_id in incident:
                tick()
                adjacency[entity_id].update(set(incident) - {entity_id})
        pending = set(adjacency)
        while pending:
            stack = [min(pending)]
            group = set()
            while stack:
                n = stack.pop()
                if n in group:
                    continue
                group.add(n)
                pending.discard(n)
                stack.extend(adjacency[n] - group)
            components.append(tuple(sorted(group)))
        complete = True
    except _Stop:
        if len(issues) >= 999:
            issues[-1] = Issue(
                code="MESH_ISSUE_LIMIT",
                message="Diagnostic limit exceeded; no mesh certified",
                stage="geometry",
            )
    if issues or not complete:
        return result()
    report = quality()
    analysis_nodes = {n.source_id: n.analysis_id for n in model.nodes}
    facets: list[RenderFacet] = []
    for compiled_element in model.elements:
        if compiled_element.kind not in {"plane3", "plane4"}:
            continue
        ids = source_elements[compiled_element.source_id].node_ids
        triangles = ((0, 1, 2),) if len(ids) == 3 else ((0, 1, 2), (0, 2, 3))
        for triangle in triangles:
            facets.append(
                RenderFacet(
                    render_id=f"render:facet:{len(facets)}",
                    analysis_element_id=compiled_element.analysis_id,
                    source_entity_id=compiled_element.source_id,
                    analysis_node_ids=(
                        analysis_nodes[ids[triangle[0]]],
                        analysis_nodes[ids[triangle[1]]],
                        analysis_nodes[ids[triangle[2]]],
                    ),
                )
            )
    render_members = tuple(
        RenderMember(
            render_id=f"render:member:{i}",
            analysis_element_id=member.analysis_id,
            source_entity_id=member.source_id,
            analysis_node_ids=(
                model.nodes[member.node_indices[0]].analysis_id,
                model.nodes[member.node_indices[1]].analysis_id,
            ),
        )
        for i, member in enumerate(e for e in model.elements if e.kind in {"frame2d", "truss2d"})
    )
    renders_by_element: dict[str, list[str]] = defaultdict(list)
    renders_by_node: dict[str, list[str]] = defaultdict(list)
    render_topology: tuple[RenderFacet | RenderMember, ...] = (*facets, *render_members)
    for facet in render_topology:
        renders_by_element[facet.analysis_element_id].append(facet.render_id)
        for node_id in facet.analysis_node_ids:
            renders_by_node[node_id].append(facet.render_id)
    maps = []
    for mapping in model.entity_map:
        ids = (
            (analysis_nodes[mapping.source_entity_id],)
            if mapping.entity_kind == "node"
            else tuple(
                analysis_nodes[n] for n in source_elements[mapping.source_entity_id].node_ids
            )
        )
        renders = tuple(
            (renders_by_node if mapping.entity_kind == "node" else renders_by_element)[
                mapping.analysis_entity_id
            ]
        )
        maps.append(
            MeshSourceMap(
                source_entity_id=mapping.source_entity_id,
                entity_kind=mapping.entity_kind or "element",
                analysis_entity_ids=(mapping.analysis_entity_id,),
                analysis_node_ids=ids,
                render_entity_ids=renders,
            )
        )
    edges = tuple(
        MeshEdge(
            edge_id=f"mesh:edge:{i}",
            node_ids=(analysis_nodes[key[0]], analysis_nodes[key[1]]),
            plane_element_ids=tuple(
                sorted(by_source[o[0]].analysis_id for o in plane_edges.get(key, ()))
            ),
            member_element_ids=tuple(
                sorted(by_source[n].analysis_id for n in member_edges.get(key, ()))
            ),
        )
        for i, key in enumerate(sorted(set(plane_edges) | set(member_edges)))
    )
    mesh_owners = tuple(
        MeshNodeOwners(
            analysis_node_id=n.analysis_id,
            source_node_id=n.source_id,
            source_element_ids=tuple(sorted(node_elements[n.source_id])),
            analysis_element_ids=tuple(
                sorted(
                    by_source[compiled_element].analysis_id
                    for compiled_element in node_elements[n.source_id]
                )
            ),
        )
        for n in model.nodes
    )
    payload = dict(
        schema_version="fea-analysis-mesh/1.0",
        seed_effect="not_used_for_explicit_mesh",
        revision_id=request.revision_id,
        revision_hash=revision_hash,
        geometry_hash=geometry_hash,
        compiled_hash=model.compiled_hash,
        cache_key=cache,
        mesh_hash="sha256:" + "0" * 64,
        generator_version=VERSION,
        implementation_hash=code_hash,
        settings=settings,
        compiler_settings=compiler,
        dof_map=model.dof_map,
        nodes=model.nodes,
        elements=model.elements,
        entity_map=model.entity_map,
        source_map=tuple(maps),
        node_owners=mesh_owners,
        edges=edges,
        render_facets=tuple(facets),
        render_members=render_members,
        quality=report,
    )
    # Canonical JSON roundtrip before hashing gives one public immutable representation.
    from pydantic_core import to_jsonable_python

    payload_json = to_jsonable_python(payload)
    payload_json["mesh_hash"] = digest(
        encoded({k: v for k, v in payload_json.items() if k != "mesh_hash"})
    )
    mesh = AnalysisMesh.model_validate(payload_json)
    if len(mesh.model_dump_json().encode()) > MAX_BYTES:
        issue("MESH_RESOURCE_LIMIT", (), "Mesh artifact exceeds 8 MiB bounded explicit profile")
        return result()
    return MeshBuildResult(quality=report, mesh=mesh)
