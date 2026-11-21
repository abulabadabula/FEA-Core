"""Bounded exact-station Cartesian grids; no coordinate tolerance merging or FE ties."""

import math
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from typing import Never

from fea_backend.domain.mesh import (
    MeshBuildResult,
    MeshGeneratedEntity,
    MeshMemberSpan,
    MeshNodeInterpolation,
    MeshQualityReport,
    MeshRequest,
)
from fea_backend.domain.models import (
    CanonicalModel,
    Element,
    Frame2D,
    Frame3D,
    Issue,
    Load,
    Node,
    Surface,
)
from fea_backend.domain.serialization import digest
from fea_backend.domain.validation import reference_issues
from fea_backend.preprocessing.mesh_assembly import assemble_generated
from fea_backend.preprocessing.meshing import encoded

Point = tuple[Fraction, ...]
Fail = Callable[[str, tuple[str, ...], str], Never]


@dataclass(frozen=True)
class Rectangle:
    source: Surface
    points: tuple[Point, ...]
    u: int
    v: int
    normal: int
    lo: Point
    hi: Point

    def contains(self, p: Point) -> bool:
        return all(self.lo[k] <= p[k] <= self.hi[k] for k in range(3))


def rectangle(element: Surface, points: dict[str, Point], fail: Fail) -> Rectangle:
    p = tuple(points[n] for n in element.node_ids)
    if len(p) != 4:
        fail(
            "MESH_DOMAIN_UNSUPPORTED", (element.id,), "Cartesian regions need four ordered corners"
        )
    first = [k for k in range(3) if p[1][k] != p[0][k]]
    last = [k for k in range(3) if p[3][k] != p[0][k]]
    if len(first) != 1 or len(last) != 1 or first == last:
        fail(
            "MESH_DOMAIN_UNSUPPORTED",
            (element.id,),
            "Only axis-aligned Cartesian rectangles verified",
        )
    u, v = first[0], last[0]
    expected = tuple(p[1][k] if k == u else p[3][k] for k in range(3))
    if p[2] != expected:
        fail("MESH_DOMAIN_UNSUPPORTED", (element.id,), "Crossed, skew or degenerate rectangle")
    return Rectangle(
        element,
        p,
        u,
        v,
        3 - u - v,
        tuple(min(q[k] for q in p) for k in range(3)),
        tuple(max(q[k] for q in p) for k in range(3)),
    )


def check_contacts(
    rectangles: list[Rectangle],
    points: dict[str, Point],
    fail: Fail,
    tick: Callable[[int], None],
    *,
    source: bool,
) -> None:
    """Contacts are shared edges/vertices. Interior crossings never create hidden ties."""
    locations = set(points.values())
    for index, a in enumerate(rectangles):
        for b in rectangles[index + 1 :]:
            tick(1)
            lo = tuple(max(a.lo[k], b.lo[k]) for k in range(3))
            hi = tuple(min(a.hi[k], b.hi[k]) for k in range(3))
            if any(lo[k] > hi[k] for k in range(3)):
                continue
            varying = [k for k in range(3) if lo[k] < hi[k]]
            ids = (a.source.id, b.source.id)
            if len(varying) > 1:
                fail("MESH_OVERLAPPING_CELLS", ids, "Coplanar regions overlap in positive area")
            for box in (a, b):
                if all(
                    box.lo[k] < lo[k] and hi[k] < box.hi[k]
                    for k in (box.u, box.v)
                    if k not in varying
                ):
                    fail(
                        "MESH_CROSSING_REGIONS",
                        ids,
                        "Contact lies inside a region; split geometry explicitly",
                    )
            if source and (lo not in locations or hi not in locations):
                fail(
                    "MESH_UNMATCHED_BOUNDARY",
                    ids,
                    "Contact endpoints need explicit shared source nodes",
                )


class _Rejected(Exception):
    pass


def generate_cartesian(
    request: MeshRequest, base: MeshQualityReport, geometry_hash: str
) -> MeshBuildResult:
    source, settings = request.model, request.settings
    issues: list[Issue] = []
    work = 0

    def fail(code: str, ids: tuple[str, ...], message: str) -> Never:
        issues.append(
            Issue(code=code, entity_ids=ids, message=message, pointer="/elements", stage="geometry")
        )
        raise _Rejected

    def tick(count: int = 1) -> None:
        nonlocal work
        work += count
        if work > settings.topology_check_budget:
            fail("MESH_TOPOLOGY_BUDGET", (), "Cartesian work budget exhausted")

    try:
        if settings.target_size_m is None or (
            settings.generation is not None and settings.generation.output_topology != "plane4"
        ):
            fail(
                "UNSUPPORTED_FEATURE",
                (),
                "Cartesian generation requires target size and four-node cells",
            )
        issues.extend(reference_issues(source))
        if issues:
            raise _Rejected
        regions = [e for e in source.elements if isinstance(e, Surface)]
        if source.building is not None:
            surface_ids = {e.id for e in regions}
            for pier in source.building.piers:
                if not set(pier.element_ids) <= surface_ids:
                    fail(
                        "MESH_BUILDING_REFERENCE",
                        (pier.id,),
                        "Wall piers must reference retained source surfaces",
                    )
        if (
            not regions
            or len(source.nodes) > settings.max_nodes
            or len(source.elements) > settings.max_elements
        ):
            fail("MESH_RESOURCE_LIMIT", (), "Missing regions or source budget exceeded")
        if any(e.kind not in {"surface", "frame2d", "truss2d", "frame3d"} for e in source.elements):
            fail("UNSUPPORTED_FEATURE", (), "Unsupported Cartesian element")
        if any(e.kind == "frame3d" and e.end_geometry is not None for e in source.elements):
            fail(
                "MESH_MEMBER_END_GEOMETRY_UNSUPPORTED",
                (),
                "Split rigid/offset end regions explicitly before meshing",
            )
        points = {n.id: tuple(Fraction(v) for v in n.coordinates) for n in source.nodes}
        at = {p: n for n, p in points.items()}
        if len(at) != len(points):
            fail("MESH_COINCIDENT_IDS", (), "Distinct source node IDs must not coincide")
        boxes = [rectangle(e, points, fail) for e in regions]
        check_contacts(boxes, points, fail, tick, source=True)
        cuts: list[set[Fraction]] = [set(), set(), set()]
        holes: dict[str, list[tuple[Fraction, Fraction, Fraction, Fraction]]] = {}
        for box in boxes:
            e, corners0, u, v = box.source, box.points, box.u, box.v
            for axis in (u, v):
                ratio = float(box.hi[axis] - box.lo[axis]) / settings.target_size_m
                if not math.isfinite(ratio) or ratio > settings.max_elements:
                    fail(
                        "MESH_RESOURCE_LIMIT", (e.id,), "Target size exceeds generated cell budget"
                    )
                count = max(1, math.ceil(ratio))
                tick(count + 1)
                cuts[axis].update(
                    box.lo[axis] + (box.hi[axis] - box.lo[axis]) * Fraction(i, count)
                    for i in range(count + 1)
                )
            local_holes: list[tuple[Fraction, Fraction, Fraction, Fraction]] = []
            if len({h.id for h in e.openings}) != len(e.openings):
                fail("MESH_OPENING_INVALID", (e.id,), "Opening IDs must be unique within a region")
            for h in e.openings:
                a, b, c, d = (Fraction(x) for x in (h.u_min_m, h.u_max_m, h.v_min_m, h.v_max_m))
                width, height = (
                    abs(corners0[1][u] - corners0[0][u]),
                    abs(corners0[3][v] - corners0[0][v]),
                )
                tol = Fraction(base.effective_tolerance_m)
                if not (
                    tol < a < b < width - tol
                    and tol < c < d < height - tol
                    and b - a > tol
                    and d - c > tol
                ):
                    fail(
                        "MESH_OPENING_INVALID",
                        (e.id, h.id),
                        "Opening must be positive and strictly inside its rectangle",
                    )
                for left, right, bottom, top in local_holes:
                    tick()
                    if not (b < left - tol or a > right + tol or d < bottom - tol or c > top + tol):
                        fail(
                            "MESH_OPENING_CONFLICT",
                            (e.id, h.id),
                            "Openings must be separated; touching/overlap is unsupported",
                        )
                local_holes.append((a, b, c, d))
                cuts[u].update(
                    corners0[0][u] + x * (1 if corners0[1][u] > corners0[0][u] else -1)
                    for x in (a, b)
                )
                cuts[v].update(
                    corners0[0][v] + x * (1 if corners0[3][v] > corners0[0][v] else -1)
                    for x in (c, d)
                )
            holes[e.id] = local_holes
        for p in points.values():
            for k in range(3):
                cuts[k].add(p[k])
        if source.building is not None:
            cuts[2].update(Fraction(s.elevation) for s in source.building.stories)

        def local(box: Rectangle, p: Point) -> tuple[Fraction, Fraction]:
            return (
                (p[box.u] - box.points[0][box.u])
                * (1 if box.points[1][box.u] > box.points[0][box.u] else -1),
                (p[box.v] - box.points[0][box.v])
                * (1 if box.points[3][box.v] > box.points[0][box.v] else -1),
            )

        def in_hole(box: Rectangle, p: Point) -> bool:
            x, y = local(box, p)
            return any(a < x < b and c < y < d for a, b, c, d in holes[box.source.id])

        for n, p in points.items():
            tick(len(boxes))
            if not any(box.contains(p) and not in_hole(box, p) for box in boxes):
                refs = tuple(
                    load.id for load in source.loads if load.kind == "nodal" and load.target_id == n
                )
                fail(
                    "MESH_OPENING_REFERENCE",
                    (n, *refs),
                    "Source node/support/load is outside retained material",
                )
        occupied = {
            v.id
            for name in (
                "nodes",
                "elements",
                "materials",
                "sections",
                "loads",
                "load_patterns",
                "load_cases",
                "load_combinations",
            )
            for v in getattr(source, name)
        }

        def identifier(kind: str, key: object) -> str:
            result = f"meshcart:{kind}:" + digest(encoded(key)).removeprefix("sha256:")
            if result in occupied:
                fail("MESH_GENERATED_ID_COLLISION", (), "Generated ID collides with source ID")
            return result

        nodes: dict[str, Node] = {}
        coordinates: dict[str, Point] = {}
        provenance: dict[str, MeshNodeInterpolation] = {}

        def add_node(box: Rectangle, p: Point) -> str:
            tick()
            node_id = at.get(p) or identifier("n", tuple(str(c) for c in p))
            if node_id not in nodes:
                if len(nodes) >= settings.max_nodes:
                    fail("MESH_RESOURCE_LIMIT", (box.source.id,), "Generated node budget exceeded")
                nodes[node_id] = Node(id=node_id, coordinates=tuple(float(c) for c in p))
                coordinates[node_id] = p
                x, y = local(box, p)
                u = x / abs(box.points[1][box.u] - box.points[0][box.u])
                v = y / abs(box.points[3][box.v] - box.points[0][box.v])
                weights = ((1 - u) * (1 - v), u * (1 - v), u * v, (1 - u) * v)
                pairs = [
                    (n, float(w)) for n, w in zip(box.source.node_ids, weights, strict=True) if w
                ]
                if p in at:
                    pairs = [(node_id, 1.0)]
                if any(w <= 0 for _, w in pairs):
                    fail("MESH_NUMERIC_RANGE", (box.source.id,), "Interpolation weights underflow")
                provenance[node_id] = MeshNodeInterpolation(
                    generated_node_id=node_id,
                    source_node_ids=tuple(n for n, _ in pairs),
                    weights=tuple(w for _, w in pairs),
                )
            return node_id

        elements: list[Element] = []
        parents: list[MeshGeneratedEntity] = []
        children: dict[str, list[Element]] = defaultdict(list)
        edge_children: dict[tuple[str, int], list[tuple[Element, int]]] = defaultdict(list)
        edges: dict[tuple[str, str], int] = defaultdict(int)

        def append(parent: str, child: Element) -> None:
            tick()
            if len(elements) >= settings.max_elements:
                fail("MESH_RESOURCE_LIMIT", (parent,), "Generated element budget exceeded")
            elements.append(child)
            children[parent].append(child)
            parents.append(MeshGeneratedEntity(generated_id=child.id, source_id=parent))

        for box in boxes:
            u, v, grid_corners = box.u, box.v, box.points
            us = sorted(
                (x for x in cuts[u] if box.lo[u] <= x <= box.hi[u]),
                reverse=grid_corners[1][u] < grid_corners[0][u],
            )
            vs = sorted(
                (x for x in cuts[v] if box.lo[v] <= x <= box.hi[v]),
                reverse=grid_corners[3][v] < grid_corners[0][v],
            )
            # Bound the candidate grid even when most cells are removed by openings.
            tick((len(us) - 1) * (len(vs) - 1))
            for j, i in product(range(len(vs) - 1), range(len(us) - 1)):
                center = tuple(
                    (us[i] + us[i + 1]) / 2
                    if k == u
                    else (vs[j] + vs[j + 1]) / 2
                    if k == v
                    else grid_corners[0][k]
                    for k in range(3)
                )
                if in_hole(box, center):
                    continue
                corners = tuple(
                    tuple(x if k == u else y if k == v else grid_corners[0][k] for k in range(3))
                    for x, y in (
                        (us[i], vs[j]),
                        (us[i + 1], vs[j]),
                        (us[i + 1], vs[j + 1]),
                        (us[i], vs[j + 1]),
                    )
                )
                ids = tuple(add_node(box, point) for point in corners)
                child = box.source.model_copy(
                    update=dict(
                        id=identifier("e", (box.source.id, i, j)), node_ids=ids, openings=()
                    )
                )
                append(box.source.id, child)
                for edge, (edge_a, edge_b) in enumerate(zip(ids, (*ids[1:], ids[0]), strict=True)):
                    edges[min(edge_a, edge_b), max(edge_a, edge_b)] += 1
                    original_edge = (
                        0
                        if j == 0 and edge == 0
                        else 1
                        if i == len(us) - 2 and edge == 1
                        else 2
                        if j == len(vs) - 2 and edge == 2
                        else 3
                        if i == 0 and edge == 3
                        else None
                    )
                    if original_edge is not None:
                        edge_children[box.source.id, original_edge].append((child, edge))
        # Source nodes are never dropped, including a constrained node on a hole boundary.
        if not set(points) <= set(nodes):
            fail(
                "MESH_OPENING_REFERENCE",
                tuple(sorted(set(points) - set(nodes))),
                "Source nodes not incident on retained cells",
            )
        spans = []
        for member in source.elements:
            if isinstance(member, Surface):
                continue
            member_a, member_b = (points[n] for n in member.node_ids)
            axes = [k for k in range(3) if member_a[k] != member_b[k]]
            if len(axes) != 1:
                fail(
                    "MESH_DOMAIN_UNSUPPORTED",
                    (member.id,),
                    "Members must follow Cartesian region boundaries",
                )
            axis = axes[0]
            stations = sorted(
                ((p[axis] - member_a[axis]) / (member_b[axis] - member_a[axis]), n)
                for n, p in coordinates.items()
                if all(p[k] == member_a[k] for k in range(3) if k != axis)
                and min(member_a[axis], member_b[axis])
                <= p[axis]
                <= max(member_a[axis], member_b[axis])
            )
            tick(len(coordinates))
            length = float(abs(member_b[axis] - member_a[axis]))
            for index, ((start, ni), (end, nj)) in enumerate(
                zip(stations, stations[1:], strict=False)
            ):
                # A common boundary may have multiple owners in different Cartesian planes.
                if tuple(sorted((ni, nj))) not in edges:
                    fail(
                        "MESH_MEMBER_BOUNDARY_CONFLICT",
                        (member.id,),
                        "Member crosses an opening, gap or unsplit edge",
                    )
                if not any(
                    all(box.contains(coordinates[n]) for n in (ni, nj))
                    and any(
                        coordinates[ni][k] == coordinates[nj][k]
                        and coordinates[ni][k] in (box.lo[k], box.hi[k])
                        for k in (box.u, box.v)
                    )
                    for box in boxes
                ):
                    fail(
                        "MESH_MEMBER_BOUNDARY_CONFLICT",
                        (member.id,),
                        "Only outer boundary members are verified",
                    )
                update: dict[str, object] = dict(
                    id=identifier("e", (member.id, index)), node_ids=(ni, nj)
                )
                if isinstance(member, (Frame2D, Frame3D)):
                    update.update(
                        releases_i=member.releases_i if index == 0 else (),
                        releases_j=member.releases_j if index == len(stations) - 2 else (),
                    )
                child_member = member.model_copy(update=update)
                append(member.id, child_member)
                spans.append(
                    MeshMemberSpan(
                        generated_element_id=child_member.id,
                        source_element_id=member.id,
                        start_m=float(start) * length,
                        end_m=float(end) * length,
                    )
                )
        loads: list[Load] = []
        load_sources: list[MeshGeneratedEntity] = []
        for load in source.loads:
            copies: list[Load]
            if load.kind == "nodal":
                copies = [load]
            elif load.kind == "edge_traction":
                copies = [
                    load.model_copy(
                        update=dict(
                            id=identifier("l", (load.id, e.id, edge)), target_id=e.id, edge=edge
                        )
                    )
                    for e, edge in edge_children[load.target_id, load.edge]
                ]
            else:
                copies = [
                    load.model_copy(
                        update=dict(id=identifier("l", (load.id, e.id)), target_id=e.id)
                    )
                    for e in children[load.target_id]
                ]
            tick(len(copies))
            if not copies:
                fail("MESH_OPENING_REFERENCE", (load.id,), "Load has no retained target")
            if len(loads) + len(copies) > 50000:
                fail("MESH_RESOURCE_LIMIT", (load.id,), "Generated load budget exceeded")
            loads.extend(copies)
            load_sources.extend(
                MeshGeneratedEntity(generated_id=c.id, source_id=load.id) for c in copies
            )
        groups = tuple(
            g.model_copy(
                update=dict(
                    entity_ids=tuple(c.id for n in g.entity_ids for c in children[n])
                    + tuple(n for n in g.entity_ids if n in points)
                )
            )
            for g in source.groups
        )
        building = source.building
        if building is not None:
            for pier in building.piers:
                if sum(len(children[n]) for n in pier.element_ids) > 2000:
                    fail(
                        "MESH_RESOURCE_LIMIT",
                        (pier.id,),
                        "Generated pier membership exceeds 2000 FE elements",
                    )
            building = building.model_copy(
                update=dict(
                    piers=tuple(
                        p.model_copy(
                            update=dict(
                                element_ids=tuple(c.id for n in p.element_ids for c in children[n])
                            )
                        )
                        for p in building.piers
                    )
                )
            )
        derived = CanonicalModel.model_validate(
            source.model_dump(mode="python")
            | dict(
                nodes=tuple(nodes[n] for n in sorted(nodes)),
                elements=tuple(elements),
                loads=tuple(loads),
                groups=groups,
                building=building,
            )
        )
        return assemble_generated(
            request,
            base,
            geometry_hash,
            derived,
            tuple(parents),
            tuple(load_sources),
            provenance,
            tuple(spans),
        )
    except _Rejected:
        return MeshBuildResult(
            quality=base.model_copy(
                update=dict(issues=tuple(issues[:1000]), passed=False, topology_complete=False)
            )
        )
