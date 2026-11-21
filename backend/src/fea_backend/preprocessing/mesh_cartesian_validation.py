"""Cartesian FE quality/topology gate, followed by the existing native compiler."""

import math
from collections import defaultdict
from fractions import Fraction
from typing import Never

from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.mesh import (
    MAX_GEOMETRY_SPAN_M,
    MeshBuildResult,
    MeshCellQuality,
    MeshQualityReport,
    MeshRequest,
)
from fea_backend.domain.models import Issue, Surface
from fea_backend.domain.serialization import content_hash
from fea_backend.domain.validation import reference_issues
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.geometry import point_on_segment
from fea_backend.preprocessing.mesh_cartesian import check_contacts, rectangle
from fea_backend.preprocessing.mesh_explicit_assembly import assemble_explicit
from fea_backend.preprocessing.meshing import MAX_BYTES


class _Rejected(Exception):
    pass


def validate_cartesian(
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
            fail("MESH_TOPOLOGY_BUDGET", (), "Cartesian topology validation budget exhausted")

    try:
        if (
            settings.generator != "explicit"
            or settings.target_size_m is not None
            or settings.generation is not None
        ):
            fail(
                "UNSUPPORTED_FEATURE",
                (),
                "Explicit Cartesian validation takes existing four-node cells",
            )
        if len(source.nodes) > settings.max_nodes or len(source.elements) > settings.max_elements:
            fail("MESH_RESOURCE_LIMIT", (), "Explicit node/element budget exceeded")
        issues.extend(reference_issues(source))
        if issues:
            raise _Rejected
        points = {n.id: n.coordinates for n in source.nodes}
        exact = {n: tuple(Fraction(x) for x in p) for n, p in points.items()}
        if any(max(abs(x) for x in p) > min(MAX_GEOMETRY_SPAN_M, 1e12) for p in points.values()):
            fail("MESH_NUMERIC_RANGE", (), "Cartesian coordinates exceed compiler range")
        surfaces = [e for e in source.elements if isinstance(e, Surface)]
        if not surfaces:
            fail("MESH_DOMAIN_UNSUPPORTED", (), "At least one Cartesian surface is required")
        if any(e.openings for e in surfaces):
            fail("MESH_REQUIRED", (), "Openings require structured-cartesian/1 generation")
        boxes = [rectangle(e, exact, fail) for e in surfaces]
        check_contacts(boxes, exact, fail, tick, source=False)
        plane_edges: dict[tuple[str, str], list[tuple[str, str, str]]] = defaultdict(list)
        member_edges: dict[tuple[str, str], list[str]] = defaultdict(list)
        lengths = [float(b.hi[k] - b.lo[k]) for b in boxes for k in (b.u, b.v)]
        reference = min(lengths)
        compiler = CompileSettings(
            shell_policy="planar_surface_cartesian" if source.dimension == 3 else "reject",
            constraint_policy="spatial_rigid_3d"
            if source.dimension == 3
            and (
                source.constraints
                or source.building
                or any(
                    e.kind == "frame3d" and (e.stiffness_modifiers or e.formulation == "timoshenko")
                    for e in source.elements
                )
            )
            else "reject",
            length_tolerance=min(base.effective_tolerance_m, 1.0),
            jacobian_tolerance=max(
                1e-30, min(1e4, settings.minimum_scaled_jacobian * reference**2)
            ),
            max_nodes=settings.max_nodes,
            max_elements=settings.max_elements,
            topology_check_budget=settings.topology_check_budget,
        )
        compiled = compile_model(
            source,
            CompileRequest(
                revision_id=request.revision_id,
                revision_hash=content_hash(source),
                settings=compiler,
            ),
        )
        if compiled.model is None:
            issues.extend(compiled.report.issues[:999])
            raise _Rejected
        strict = {
            "COINCIDENT_NODES",
            "UNUSED_NODE",
            "DUPLICATE_ELEMENT",
            "UNCONNECTED_MEMBER_INTERSECTION",
            "NODE_ON_MEMBER_INTERIOR",
            "TOPOLOGY_CHECK_LIMIT",
        }
        for issue in compiled.report.issues:
            if issue.code in strict:
                fail("MESH_" + issue.code, tuple(issue.entity_ids), issue.message)
        lookup = {e.source_id: e.analysis_id for e in compiled.model.elements}
        metrics = []
        for box in boxes:
            a, b = (float(box.hi[k] - box.lo[k]) for k in (box.u, box.v))
            small, large = min(a, b), max(a, b)
            # Same dimensionless reference-square metric as the explicit planar gate.
            aspect = max(large / small, large * large / (a * b))
            scaled = a * b / (4 * large * large)
            if (
                small <= base.effective_tolerance_m
                or aspect > settings.maximum_aspect_ratio
                or scaled < settings.minimum_scaled_jacobian
            ):
                fail(
                    "MESH_CELL_QUALITY",
                    (box.source.id,),
                    "Cell edge/aspect/scaled Jacobian exceeds policy",
                )
            metrics.append(
                MeshCellQuality(
                    source_entity_id=box.source.id,
                    analysis_entity_id=lookup[box.source.id],
                    area_m2=a * b,
                    minimum_edge_m=small,
                    maximum_edge_m=large,
                    aspect_ratio=aspect,
                    minimum_scaled_jacobian=scaled,
                )
            )
            ids = box.source.node_ids
            for a_id, b_id in zip(ids, (*ids[1:], ids[0]), strict=True):
                plane_edges[min(a_id, b_id), max(a_id, b_id)].append((box.source.id, a_id, b_id))
        for member in source.elements:
            if member.kind != "surface":
                key = (min(member.node_ids), max(member.node_ids))
                if len(key) != 2 or key not in plane_edges:
                    fail(
                        "MESH_MEMBER_BOUNDARY_CONFLICT",
                        (member.id,),
                        "Member must match an actual FE surface edge",
                    )
                member_edges[key].append(member.id)
        # No implicit ID merging, including two IDs within the declared geometry tolerance.
        ordered_ids = sorted(points)
        for index, n in enumerate(ordered_ids):
            for other in ordered_ids[index + 1 :]:
                tick()
                if math.dist(points[n], points[other]) <= base.effective_tolerance_m:
                    fail(
                        "MESH_COINCIDENT_IDS",
                        (n, other),
                        "Coincident source IDs require explicit repair",
                    )
        for key, owners in plane_edges.items():
            edge_a, edge_b = (points[n] for n in key)
            for n, p in points.items():
                tick()
                if n not in key and point_on_segment(p, edge_a, edge_b, base.effective_tolerance_m):
                    fail(
                        "MESH_HANGING_NODE",
                        (*tuple(o[0] for o in owners), n),
                        "Node lies on an unsplit FE edge",
                    )
        incident: dict[str, set[str]] = defaultdict(set)
        for e in source.elements:
            for n in e.node_ids:
                incident[n].add(e.id)
        pending = {e.id for e in source.elements}
        components = []
        by_id = {e.id: e for e in source.elements}
        while pending:
            stack = [min(pending)]
            group = set()
            while stack:
                n = stack.pop()
                if n in group:
                    continue
                group.add(n)
                pending.discard(n)
                for node in by_id[n].node_ids:
                    tick()
                    stack.extend(incident[node] - group)
            components.append(tuple(sorted(group)))
        report = base.model_copy(
            update=dict(
                issues=(),
                cells=tuple(metrics),
                connected_components=tuple(components),
                topology_complete=True,
                passed=True,
            )
        )
        mesh = assemble_explicit(
            request, report, geometry_hash, compiled.model, compiler, plane_edges, member_edges
        )
        if len(mesh.model_dump_json().encode()) > MAX_BYTES:
            fail("MESH_RESOURCE_LIMIT", (), "Mesh artifact exceeds 8 MiB")
        return MeshBuildResult(quality=report, mesh=mesh)
    except _Rejected:
        return MeshBuildResult(
            quality=base.model_copy(
                update=dict(issues=tuple(issues[:1000]), passed=False, topology_complete=False)
            )
        )
