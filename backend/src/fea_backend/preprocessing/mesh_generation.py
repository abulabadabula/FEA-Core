"""Bounded conforming rectangle subdivision; explicit validation remains the gate."""

import math
from collections import defaultdict
from fractions import Fraction
from typing import Never

from fea_backend.domain.mesh import (
    MeshBuildResult,
    MeshGeneratedEntity,
    MeshGenerationSettings,
    MeshNodeInterpolation,
    MeshQualityReport,
    MeshRequest,
)
from fea_backend.domain.models import CanonicalModel, Issue, Load, Node, Surface
from fea_backend.domain.serialization import digest
from fea_backend.preprocessing.meshing import build_mesh, encoded

VERSION = "structured-rectangle/1"


class _StopGeneration(Exception):
    pass


def generate_mesh(
    request: MeshRequest, base: MeshQualityReport, geometry_hash: str
) -> MeshBuildResult:
    if request.settings.generator_version == "structured-cartesian/1":
        from fea_backend.preprocessing.mesh_cartesian import generate_cartesian

        return generate_cartesian(request, base, geometry_hash)
    if request.settings.generator_version == "structured-boundary/1":
        from fea_backend.preprocessing.mesh_boundary import generate_boundary

        return generate_boundary(request, base, geometry_hash)
    settings, source = request.settings, request.model
    diagnostics: list[Issue] = []
    used = 0

    def fail(code: str, entities: tuple[str, ...], message: str) -> Never:
        diagnostics.append(Issue(code=code, entity_ids=entities, message=message, stage="geometry"))
        raise _StopGeneration()

    def tick() -> None:
        nonlocal used
        used += 1
        if used > settings.topology_check_budget:
            fail("MESH_TOPOLOGY_BUDGET", (), "Generation work budget exhausted; no mesh certified")

    explicit_settings = settings.model_copy(
        update=dict(
            generator="explicit",
            generator_version="explicit-planar/1",
            target_size_m=None,
            generation=None,
        )
    )
    try:
        if settings.generator_version != VERSION or settings.target_size_m is None:
            fail(
                "UNSUPPORTED_FEATURE",
                (),
                "Generation requires structured-rectangle/1 and target_size_m",
            )
        if source.dimension != 2 or not source.elements:
            fail("UNSUPPORTED_FEATURE", (), "Rectangle generation requires nonempty 2D regions")
        if any(e.kind != "surface" or len(e.node_ids) != 4 for e in source.elements):
            fail(
                "UNSUPPORTED_FEATURE",
                tuple(e.id for e in source.elements),
                "Generation supports four-corner plane regions only; members are not split",
            )
        if source.constraints or source.groups or source.mass_sources or source.functions:
            fail(
                "UNSUPPORTED_FEATURE",
                (),
                "Generation of constraints/groups/mass/functions is unsupported",
            )
        if any(v.kind not in {"nodal", "body_force", "edge_traction"} for v in source.loads):
            fail(
                "UNSUPPORTED_FEATURE",
                (),
                "Generation supports nodal forces, body forces and edge traction",
            )
        original = build_mesh(
            MeshRequest(model=source, revision_id=request.revision_id, settings=explicit_settings)
        )
        if original.mesh is None:
            diagnostics.extend(original.quality.issues)
            raise _StopGeneration()
        topology = (settings.generation or MeshGenerationSettings()).output_topology
        points = {n.id: n.coordinates for n in source.nodes}
        dimensions: dict[str, tuple[int, int]] = {}
        total_cells = 0
        for e in source.elements:
            tick()
            p = [points[n] for n in e.node_ids]
            if (
                len({v[0] for v in p}) != 2
                or len({v[1] for v in p}) != 2
                or any(
                    (a[0] == b[0]) == (a[1] == b[1]) for a, b in zip(p, (*p[1:], p[0]), strict=True)
                )
            ):
                fail(
                    "MESH_DOMAIN_UNSUPPORTED",
                    (e.id,),
                    "Source region must be an axis-aligned rectangle",
                )
            # Bound every CST diagonal too, not just the sides of its parent grid cell.
            step = settings.target_size_m / (math.sqrt(2) if topology == "plane3" else 1)
            lengths = (math.dist(p[0], p[1]), math.dist(p[1], p[2]))
            ratios = tuple(v / step if step > 0 else math.inf for v in lengths)
            if any(not math.isfinite(v) or v > settings.max_elements for v in ratios):
                fail("MESH_RESOURCE_LIMIT", (e.id,), "Requested target size exceeds mesh budget")
            nx, ny = (max(1, math.ceil(v)) for v in ratios)
            total_cells += nx * ny * (2 if topology == "plane3" else 1)
            if total_cells > settings.max_elements:
                fail("MESH_RESOURCE_LIMIT", (e.id,), "Generated element budget exceeded")
            dimensions[e.id] = nx, ny

        occupied = {
            v.id
            for collection in (
                source.nodes,
                source.elements,
                source.materials,
                source.sections,
                source.loads,
                source.load_patterns,
                source.load_cases,
                source.load_combinations,
            )
            for v in collection
        }

        def identifier(kind: str, key: object) -> str:
            value = f"meshgen:{kind}:" + digest(encoded(key)).removeprefix("sha256:")
            if value in occupied:
                fail("MESH_GENERATED_ID_COLLISION", (), "Generated ID collides with a source ID")
            return value

        generated_nodes: dict[str, Node] = {}
        interpolation: dict[str, MeshNodeInterpolation] = {}
        elements: list[Surface] = []
        element_sources: list[MeshGeneratedEntity] = []
        children: dict[str, list[Surface]] = defaultdict(list)
        boundary_children: dict[tuple[str, int], list[tuple[Surface, int]]] = defaultdict(list)

        def add_node(e: Surface, i: int, j: int, nx: int, ny: int) -> str:
            tick()
            u, v = i / nx, j / ny
            weights = ((1 - u) * (1 - v), u * (1 - v), u * v, (1 - u) * v)
            pairs = tuple(sorted((n, w) for n, w in zip(e.node_ids, weights, strict=True) if w > 0))
            if len(pairs) == 1:
                node_id = pairs[0][0]
            elif len(pairs) == 2:
                # The shared edge key uses source identity, never coordinate coincidence.
                edge_nodes = tuple(n for n, _ in pairs)
                along = Fraction(i, nx) if j in {0, ny} else Fraction(j, ny)
                start, end = (
                    (e.node_ids[0], e.node_ids[1])
                    if j == 0
                    else (
                        (e.node_ids[3], e.node_ids[2])
                        if j == ny
                        else (
                            (e.node_ids[0], e.node_ids[3])
                            if i == 0
                            else (e.node_ids[1], e.node_ids[2])
                        )
                    )
                )
                if start > end:
                    along = 1 - along
                node_id = identifier("n", ("edge", edge_nodes, along.numerator, along.denominator))
                pairs = ((edge_nodes[0], float(1 - along)), (edge_nodes[1], float(along)))
            else:
                node_id = identifier("n", ("region", e.id, i, j, nx, ny))
            if node_id not in generated_nodes:
                if len(generated_nodes) >= settings.max_nodes:
                    fail("MESH_RESOURCE_LIMIT", (e.id,), "Generated node budget exceeded")
                origin = points[pairs[0][0]]
                coordinates = tuple(
                    origin[k] + math.fsum(w * (points[n][k] - origin[k]) for n, w in pairs)
                    for k in range(3)
                )
                generated_nodes[node_id] = Node(id=node_id, coordinates=coordinates)
                interpolation[node_id] = MeshNodeInterpolation(
                    generated_node_id=node_id,
                    source_node_ids=tuple(n for n, _ in pairs),
                    weights=tuple(w for _, w in pairs),
                )
            return node_id

        for entity in source.elements:
            assert isinstance(entity, Surface)  # Checked explicitly before any subdivision.
            nx, ny = dimensions[entity.id]
            grid = [[add_node(entity, i, j, nx, ny) for i in range(nx + 1)] for j in range(ny + 1)]
            boundary = {}
            for edge, chain in enumerate(
                (grid[0], [row[-1] for row in grid], grid[-1], [row[0] for row in grid])
            ):
                for a, b in zip(chain, chain[1:], strict=False):
                    boundary[tuple(sorted((a, b)))] = edge
            for j in range(ny):
                for i in range(nx):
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
                        child = entity.model_copy(
                            update=dict(
                                id=identifier("e", (entity.id, i, j, part, nx, ny, topology)),
                                node_ids=cell,
                            )
                        )
                        elements.append(child)
                        children[entity.id].append(child)
                        element_sources.append(
                            MeshGeneratedEntity(generated_id=child.id, source_id=entity.id)
                        )
                        for edge, (a, b) in enumerate(zip(cell, (*cell[1:], cell[0]), strict=True)):
                            source_edge = boundary.get(tuple(sorted((a, b))))
                            if source_edge is not None:
                                boundary_children[entity.id, source_edge].append((child, edge))
        loads: list[Load] = []
        load_sources = []
        for load in source.loads:
            tick()
            copies: list[tuple[Load, str]]
            if load.kind == "nodal":
                copies = [(load, load.id)]
            elif load.kind == "edge_traction":
                copies = [
                    (
                        load.model_copy(
                            update=dict(
                                id=identifier("l", (load.id, child.id, edge)),
                                target_id=child.id,
                                edge=edge,
                            )
                        ),
                        load.id,
                    )
                    for child, edge in boundary_children[load.target_id, load.edge]
                ]
            else:
                copies = [
                    (
                        load.model_copy(
                            update=dict(id=identifier("l", (load.id, child.id)), target_id=child.id)
                        ),
                        load.id,
                    )
                    for child in children[load.target_id]
                ]
            if len(loads) + len(copies) > 50000:
                fail("MESH_RESOURCE_LIMIT", (load.id,), "Generated load budget exceeded")
            for copy, parent_load in copies:
                tick()
                loads.append(copy)
                load_sources.append(
                    MeshGeneratedEntity(generated_id=copy.id, source_id=parent_load)
                )
        data = source.model_dump(mode="python")
        data.update(
            nodes=tuple(generated_nodes[k] for k in sorted(generated_nodes)),
            elements=tuple(elements),
            loads=tuple(loads),
        )
        derived = CanonicalModel.model_validate(data)
        from fea_backend.preprocessing.mesh_assembly import assemble_generated

        return assemble_generated(
            request,
            base,
            geometry_hash,
            derived,
            tuple(element_sources),
            tuple(load_sources),
            interpolation,
        )
    except _StopGeneration:
        return MeshBuildResult(
            quality=base.model_copy(
                update=dict(issues=tuple(diagnostics[:1000]), topology_complete=False, passed=False)
            )
        )
