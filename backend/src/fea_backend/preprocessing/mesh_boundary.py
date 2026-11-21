"""Conforming rectangle grids with explicitly shared boundary member stations."""

import math
from collections import defaultdict
from fractions import Fraction
from typing import Never

from fea_backend.domain.mesh import (
    MeshBuildResult,
    MeshGeneratedEntity,
    MeshGenerationSettings,
    MeshMemberSpan,
    MeshNodeInterpolation,
    MeshQualityReport,
    MeshRequest,
)
from fea_backend.domain.models import CanonicalModel, Element, Issue, Load, Node, Surface
from fea_backend.domain.serialization import digest
from fea_backend.domain.validation import reference_issues
from fea_backend.preprocessing.mesh_assembly import assemble_generated
from fea_backend.preprocessing.meshing import encoded


class _Rejected(Exception):
    pass


def generate_boundary(
    request: MeshRequest, base: MeshQualityReport, geometry_hash: str
) -> MeshBuildResult:
    source, settings = request.model, request.settings
    issues: list[Issue] = []
    work = 0

    def fail(code: str, ids: tuple[str, ...], message: str) -> Never:
        issues.append(Issue(code=code, entity_ids=ids, message=message, stage="geometry"))
        raise _Rejected

    def tick(count: int = 1) -> None:
        nonlocal work
        work += count
        if work > settings.topology_check_budget:
            fail("MESH_TOPOLOGY_BUDGET", (), "Boundary generation work budget exhausted")

    try:
        if source.dimension != 2 or settings.target_size_m is None:
            fail("UNSUPPORTED_FEATURE", (), "Boundary generation requires 2D and target_size_m")
        issues.extend(reference_issues(source))
        if issues:
            raise _Rejected
        if source.constraints or source.groups or source.functions or source.mass_sources:
            fail(
                "UNSUPPORTED_FEATURE",
                (),
                "Generation of constraints/groups/mass/functions is unsupported",
            )
        if any(e.kind not in {"surface", "frame2d", "truss2d"} for e in source.elements):
            fail(
                "UNSUPPORTED_FEATURE",
                (),
                "Boundary generation supports plane regions and 2D members",
            )
        if any(
            load.kind not in {"nodal", "body_force", "edge_traction", "uniform_frame"}
            for load in source.loads
        ):
            fail("UNSUPPORTED_FEATURE", (), "Unsupported generated load kind")
        regions = [e for e in source.elements if isinstance(e, Surface)]
        if not regions:
            fail("MESH_DOMAIN_UNSUPPORTED", (), "At least one rectangular plane region is required")
        points = {n.id: tuple(Fraction(v) for v in n.coordinates) for n in source.nodes}
        at = {p: n for n, p in points.items()}
        if len(at) != len(points):
            fail(
                "MESH_DOMAIN_UNSUPPORTED",
                (),
                "Distinct source node IDs have coincident coordinates",
            )
        topology = (settings.generation or MeshGenerationSettings()).output_topology
        step = settings.target_size_m / (math.sqrt(2) if topology == "plane3" else 1)
        cuts: list[set[Fraction]] = [set(), set()]
        source_edges: list[tuple[str, str]] = []
        for e in regions:
            tick()
            polygon = [points[n] for n in e.node_ids]
            if (
                len(polygon) != 4
                or len({v[0] for v in polygon}) != 2
                or len({v[1] for v in polygon}) != 2
                or any(v[2] != 0 for v in polygon)
                or any(
                    (a[0] == b[0]) == (a[1] == b[1])
                    for a, b in zip(polygon, (*polygon[1:], polygon[0]), strict=True)
                )
            ):
                fail(
                    "MESH_DOMAIN_UNSUPPORTED",
                    (e.id,),
                    "Region must be an axis-aligned XY rectangle",
                )
            source_edges.extend(zip(e.node_ids, (*e.node_ids[1:], e.node_ids[0]), strict=True))
            for axis in (0, 1):
                lo, hi = min(v[axis] for v in polygon), max(v[axis] for v in polygon)
                ratio = float(hi - lo) / step if step else math.inf
                if not math.isfinite(ratio) or ratio > settings.max_elements:
                    fail("MESH_RESOURCE_LIMIT", (e.id,), "Requested target exceeds element budget")
                count = max(1, math.ceil(ratio))
                tick(count + 1)
                cuts[axis].update(lo + (hi - lo) * Fraction(i, count) for i in range(count + 1))
                if len(cuts[axis]) > settings.max_nodes:
                    fail("MESH_RESOURCE_LIMIT", (), "Global station budget exceeded")

        def on_segment(
            p: tuple[Fraction, ...], a: tuple[Fraction, ...], b: tuple[Fraction, ...]
        ) -> bool:
            return (
                p[2] == a[2] == b[2]
                and all(min(a[k], b[k]) <= p[k] <= max(a[k], b[k]) for k in (0, 1))
                and ((a[0] == b[0] == p[0]) or (a[1] == b[1] == p[1]))
            )

        for n, p in points.items():
            found = False
            for a, b in source_edges:
                tick()
                if on_segment(p, points[a], points[b]):
                    found = True
                    break
            if not found:
                fail("MESH_DOMAIN_UNSUPPORTED", (n,), "Source nodes must lie on region boundaries")
            for axis in (0, 1):
                cuts[axis].add(p[axis])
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
            value = f"meshgen:{kind}:" + digest(encoded(key)).removeprefix("sha256:")
            if value in occupied:
                fail("MESH_GENERATED_ID_COLLISION", (), "Generated ID collides with source ID")
            return value

        nodes: dict[str, Node] = {}
        provenance: dict[str, MeshNodeInterpolation] = {}
        rational: dict[str, tuple[Fraction, ...]] = {}
        elements: list[Element] = []
        parents: list[MeshGeneratedEntity] = []
        spans: list[MeshMemberSpan] = []
        children: dict[str, list[Element]] = defaultdict(list)
        edge_children: dict[tuple[str, int], list[tuple[Element, int]]] = defaultdict(list)
        plane_edges: set[tuple[str, str]] = set()
        boundary_nodes: set[str] = set()

        def add_node(e: Surface, u: Fraction, v: Fraction) -> str:
            tick()
            weights = ((1 - u) * (1 - v), u * (1 - v), u * v, (1 - u) * v)
            pairs = sorted((n, w) for n, w in zip(e.node_ids, weights, strict=True) if w)
            coordinate = tuple(
                sum((points[n][k] * w for n, w in pairs), Fraction()) for k in range(3)
            )
            node_id = at.get(coordinate)
            if node_id is not None:
                pairs = [(node_id, Fraction(1))]
            elif len(pairs) == 2:
                n, w = pairs[1]
                node_id = identifier("n", ("edge", pairs[0][0], n, w.numerator, w.denominator))
            else:
                node_id = identifier(
                    "n", ("region", e.id, u.numerator, u.denominator, v.numerator, v.denominator)
                )
            if node_id not in nodes:
                if len(nodes) >= settings.max_nodes:
                    fail("MESH_RESOURCE_LIMIT", (e.id,), "Generated node budget exceeded")
                nodes[node_id] = Node(id=node_id, coordinates=tuple(float(c) for c in coordinate))
                rational[node_id] = coordinate
                weights64 = tuple(float(w) for _, w in pairs)
                if any(w <= 0 for w in weights64):
                    fail(
                        "MESH_DOMAIN_UNSUPPORTED",
                        (e.id,),
                        "Boundary station interpolation is not representable in float64",
                    )
                provenance[node_id] = MeshNodeInterpolation(
                    generated_node_id=node_id,
                    source_node_ids=tuple(n for n, _ in pairs),
                    weights=weights64,
                )
            return node_id

        total = 0
        for e in regions:
            p0, p1, _, p3 = [points[n] for n in e.node_ids]
            ax = 0 if p1[0] != p0[0] else 1
            ay = 1 - ax
            us = sorted(
                (x - p0[ax]) / (p1[ax] - p0[ax])
                for x in cuts[ax]
                if min(p0[ax], p1[ax]) <= x <= max(p0[ax], p1[ax])
            )
            vs = sorted(
                (y - p0[ay]) / (p3[ay] - p0[ay])
                for y in cuts[ay]
                if min(p0[ay], p3[ay]) <= y <= max(p0[ay], p3[ay])
            )
            total += (len(us) - 1) * (len(vs) - 1) * (2 if topology == "plane3" else 1)
            if total > settings.max_elements:
                fail("MESH_RESOURCE_LIMIT", (e.id,), "Generated cell budget exceeded")
            grid = [[add_node(e, u, v) for u in us] for v in vs]
            boundary: dict[tuple[str, str], int] = {}
            for edge, chain in enumerate(
                (grid[0], [r[-1] for r in grid], grid[-1], [r[0] for r in grid])
            ):
                boundary_nodes.update(chain)
                for a, b in zip(chain, chain[1:], strict=False):
                    key = (min(a, b), max(a, b))
                    boundary[key] = edge
                    plane_edges.add(key)
            for j in range(len(vs) - 1):
                for i in range(len(us) - 1):
                    corners = (grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i])
                    cells = (
                        (corners,)
                        if topology == "plane4"
                        else (
                            (corners[0], corners[1], corners[2]),
                            (corners[0], corners[2], corners[3]),
                        )
                    )
                    for part, cell in enumerate(cells):
                        tick()
                        child = e.model_copy(
                            update=dict(
                                id=identifier(
                                    "e",
                                    (
                                        e.id,
                                        tuple(str(t) for t in (us[i], us[i + 1], vs[j], vs[j + 1])),
                                        part,
                                        topology,
                                    ),
                                ),
                                node_ids=cell,
                            )
                        )
                        elements.append(child)
                        children[e.id].append(child)
                        parents.append(MeshGeneratedEntity(generated_id=child.id, source_id=e.id))
                        for edge, (a, b) in enumerate(zip(cell, (*cell[1:], cell[0]), strict=True)):
                            original_edge = boundary.get((min(a, b), max(a, b)))
                            if original_edge is not None:
                                edge_children[e.id, original_edge].append((child, edge))

        for member in source.elements:
            if isinstance(member, Surface):
                continue
            member_a, member_b = (points[n] for n in member.node_ids)
            if (member_a[0] == member_b[0]) == (member_a[1] == member_b[1]):
                fail(
                    "MESH_DOMAIN_UNSUPPORTED",
                    (member.id,),
                    "Members must follow rectangle boundaries",
                )
            axis = 0 if member_a[0] != member_b[0] else 1
            stations = []
            for n in boundary_nodes:
                tick()
                if on_segment(rational[n], member_a, member_b):
                    stations.append(
                        (
                            (rational[n][axis] - member_a[axis])
                            / (member_b[axis] - member_a[axis]),
                            n,
                        )
                    )
            stations.sort()
            if (
                not stations
                or stations[0][1] != member.node_ids[0]
                or stations[-1][1] != member.node_ids[1]
            ):
                fail(
                    "MESH_DOMAIN_UNSUPPORTED",
                    (member.id,),
                    "Member endpoints must belong to plane boundaries",
                )
            length = math.dist(tuple(float(v) for v in member_a), tuple(float(v) for v in member_b))
            for index, ((start, ni), (end, nj)) in enumerate(
                zip(stations, stations[1:], strict=False)
            ):
                tick()
                if (min(ni, nj), max(ni, nj)) not in plane_edges:
                    fail(
                        "MESH_DOMAIN_UNSUPPORTED",
                        (member.id,),
                        "Member crosses a gap or a region interior",
                    )
                if len(elements) >= settings.max_elements:
                    fail("MESH_RESOURCE_LIMIT", (member.id,), "Generated member budget exceeded")
                update: dict[str, object] = dict(
                    id=identifier("e", (member.id, index)), node_ids=(ni, nj)
                )
                if member.kind == "frame2d":
                    update.update(
                        releases_i=member.releases_i if index == 0 else (),
                        releases_j=member.releases_j if index == len(stations) - 2 else (),
                    )
                child_member = member.model_copy(update=update)
                elements.append(child_member)
                children[member.id].append(child_member)
                parents.append(
                    MeshGeneratedEntity(generated_id=child_member.id, source_id=member.id)
                )
                spans.append(
                    MeshMemberSpan(
                        generated_element_id=child_member.id,
                        source_element_id=member.id,
                        start_m=float(start) * length,
                        end_m=float(end) * length,
                    )
                )
        loads: list[Load] = []
        load_sources = []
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
            if len(loads) + len(copies) > 50000:
                fail("MESH_RESOURCE_LIMIT", (load.id,), "Generated load budget exceeded")
            for copy in copies:
                loads.append(copy)
                load_sources.append(MeshGeneratedEntity(generated_id=copy.id, source_id=load.id))
        derived = CanonicalModel.model_validate(
            source.model_dump(mode="python")
            | dict(
                nodes=tuple(nodes[n] for n in sorted(nodes)),
                elements=tuple(elements),
                loads=tuple(loads),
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
