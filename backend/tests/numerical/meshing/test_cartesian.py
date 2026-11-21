"""Independent R10 topology, opening integrals, constitutive patch and replay checks."""

import json
from uuid import UUID

import numpy as np
import pytest

from fea_backend.domain.compilation import CompileRequest, PrescribedDisplacement
from fea_backend.domain.mesh import MeshRequest
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.mesh_execution import resolve_mesh
from fea_backend.preprocessing.meshing import build_mesh
from fea_backend.solvers.native.shell.kernel import solve
from fea_backend.solvers.native.shell.verification import surface_benchmark
from tests.evidence import completion_evidence
from tests.numerical.meshing.test_boundary import source as plane_source


def record(name, value):
    out = completion_evidence("R10") / "numerical"
    out.mkdir(parents=True, exist_ok=True)
    (out / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def opening():
    return dict(id="window", u_min_m=0.2, u_max_m=0.6, v_min_m=0.3, v_max_m=0.7)


def specimen(behavior="Shell-Thick", holes=False, mixed=False, plane="XY", reverse=False):
    value = surface_benchmark(behavior, mixed=mixed)
    if holes:
        value["elements"][0]["openings"] = [opening()]
    value["loads"] = [
        dict(
            id="traction",
            kind="surface_traction",
            pattern_id="pattern",
            target_id="shell",
            coordinate_system="local",
            value=[0, 0, -100],
        )
    ]
    if behavior == "Membrane":
        value["loads"] = []
    if reverse:
        value["elements"][0]["node_ids"] = ["n0", "n3", "n2", "n1"]
    for n in value["nodes"]:
        x, y, z = n["coordinates"]
        n["coordinates"] = [x, y, z] if plane == "XY" else [x, z, y] if plane == "XZ" else [z, x, y]
    return value


def request(value=None, target=0.25, **settings):
    return MeshRequest.model_validate(
        dict(
            model=value or specimen(),
            revision_id=str(UUID(int=1010)),
            settings=dict(
                generator="generate",
                generator_version="structured-cartesian/1",
                target_size_m=target,
                **settings,
            ),
        )
    )


def generated(req):
    result = build_mesh(req)
    assert result.mesh is not None, result.quality.issues
    return result.mesh


@pytest.mark.parametrize("plane", ["XY", "XZ", "YZ"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("holes", [False, True])
@pytest.mark.parametrize("behavior", ["Shell-Thick", "Shell-Thin", "Plate-Thin"])
def test_opening_independent_area_force_moment_support_scope_replay(
    plane, reverse, holes, behavior
):
    req = request(specimen(behavior, holes=holes, plane=plane, reverse=reverse))
    source_before = req.model.model_dump_json()
    mesh = generated(req)
    model = mesh.generation.generated_model
    assert resolve_mesh(req.model, req.revision_id, content_hash(req.model), mesh) == model
    assert generated(req) == mesh
    assert model.supports == req.model.supports and model.constraints == req.model.constraints
    assert req.model.model_dump_json() == source_before
    # Independent rectangle subtraction, centroid and constant traction integration.
    area = 1 - 0.4 * 0.4 if holes else 1
    first_u = 0.5 - (0.4 * 0.4) * 0.4 if holes else 0.5
    first_v = 0.5 - (0.4 * 0.4) * 0.5 if holes else 0.5
    assert sum(c.area_m2 for c in mesh.quality.cells) == pytest.approx(area, abs=2e-14)
    compiled = compile_model(
        model,
        CompileRequest(
            revision_id=req.revision_id,
            revision_hash=content_hash(model),
            settings=mesh.compiler_settings,
        ),
    )
    assert compiled.model is not None, compiled.report.issues
    system = compiled.model
    result = solve(system)
    force = np.zeros(3)
    moment = np.zeros(3)
    coords = {n.id: n.coordinates for n in model.nodes}
    for d in system.dof_map.entries:
        value = result.cases[0].reactions[d.index]
        axis = ("UX", "UY", "UZ", "RX", "RY", "RZ").index(d.dof)
        if axis < 3:
            vector = np.eye(3)[axis] * value
            force += vector
            moment += np.cross(coords[d.node_id], vector)
        else:
            moment[axis - 3] += value
    corners = [coords[n] for n in req.model.elements[0].node_ids]
    ex = np.subtract(corners[1], corners[0])
    ey = np.subtract(corners[3], corners[0])
    normal = np.cross(ex, ey)
    expected_force = 100 * area * normal
    expected_moment = np.cross(first_u * ex + first_v * ey, 100 * normal)
    np.testing.assert_allclose(force, expected_force, atol=2e-7, rtol=2e-9)
    np.testing.assert_allclose(moment, expected_moment, atol=2e-7, rtol=2e-9)
    record(
        f"integral-{behavior}-{plane}-{reverse}-{holes}",
        dict(
            expected_area_m2=area,
            actual_area_m2=sum(c.area_m2 for c in mesh.quality.cells),
            expected_force_N=expected_force.tolist(),
            actual_force_N=force.tolist(),
            expected_moment_Nm=expected_moment.tolist(),
            actual_moment_Nm=moment.tolist(),
            maximum_force_error_N=float(max(abs(force - expected_force))),
            maximum_moment_error_Nm=float(max(abs(moment - expected_moment))),
            absolute_tolerance=2e-7,
            relative_tolerance=2e-9,
            support_policy="original_nodes_only",
            original_supports=len(req.model.supports),
            generated_supports=len(model.supports),
            mesh_hash=mesh.mesh_hash,
        ),
    )


@pytest.mark.parametrize("target", [0.5, 0.25, 0.125])
@pytest.mark.parametrize("plane", ["XY", "XZ", "YZ"])
def test_refined_membrane_affine_patch(target, plane):
    mesh = generated(request(specimen("Membrane", plane=plane), target))
    model = mesh.generation.generated_model
    axes = (0, 1) if plane == "XY" else (0, 2) if plane == "XZ" else (1, 2)
    prescribed = []
    for n in model.nodes:
        x, y = (n.coordinates[k] for k in axes)
        if x in (0, 1) or y in (0, 1):
            for axis, value in ((axes[0], 0.001 * x), (axes[1], 0.0)):
                prescribed.append(
                    PrescribedDisplacement(node_id=n.id, dof=("UX", "UY", "UZ")[axis], value=value)
                )
    # Boundary displacements are explicit test data, never generated supports.
    from fea_backend.domain.models import Support

    boundary = {d.node_id for d in prescribed}
    model = model.model_copy(
        update=dict(
            supports=tuple(
                Support(node_id=n, fixed_dofs=tuple(("UX", "UY", "UZ")[k] for k in axes))
                for n in sorted(boundary)
            )
        )
    )
    settings = mesh.compiler_settings.model_copy(
        update=dict(prescribed_displacements=tuple(prescribed))
    )
    compiled = compile_model(
        model,
        CompileRequest(
            revision_id=mesh.revision_id, revision_hash=content_hash(model), settings=settings
        ),
    )
    assert compiled.model is not None, compiled.report.issues
    result = solve(compiled.model)
    maximum_error = 0.0
    for field in result.shells:
        for point in field.cases[0].points:
            assert point.membrane_force == pytest.approx((1000.0, 0.0, 0.0), abs=2e-8)
            maximum_error = max(
                maximum_error,
                max(
                    abs(a - b)
                    for a, b in zip(point.membrane_force, (1000.0, 0.0, 0.0), strict=True)
                ),
            )
    record(
        f"patch-{plane}-{target}",
        dict(
            expected_N_per_m=[1000.0, 0.0, 0.0],
            maximum_error_N_per_m=maximum_error,
            absolute_tolerance=2e-8,
            target_size_m=target,
            nodes=len(mesh.nodes),
            elements=len(mesh.elements),
            mesh_hash=mesh.mesh_hash,
        ),
    )


def test_matching_plate_wall_and_boundary_members_keep_source_stations_properties():
    value = specimen(mixed=True)
    value["nodes"].extend(
        [
            dict(id="n4", coordinates=[0, 0, 1]),
            dict(id="n5", coordinates=[1, 0, 1]),
            dict(id="station", coordinates=[0.3, 0, 0]),
        ]
    )
    value["elements"].append(
        dict(value["elements"][0], id="wall", node_ids=["n0", "n1", "n5", "n4"])
    )
    value["elements"][1].update(
        rotation=0.2,
        releases_i=["RX"],
        stiffness_modifiers=dict(kind="frame", basis="explicit test", axial=0.8),
    )
    value["loads"].append(
        dict(
            id="beam-load",
            kind="uniform_frame",
            pattern_id="pattern",
            target_id="beam0",
            coordinate_system="local",
            value=[3, 4, 5],
        )
    )
    mesh = generated(request(value, 0.4))
    assert any(len(e.plane_element_ids) == 2 and e.member_element_ids for e in mesh.edges)
    spans = [s for s in mesh.generation.member_spans if s.source_element_id == "beam0"]
    assert any(s.start_m == 0.3 or s.end_m == 0.3 for s in spans)
    assert sum(s.end_m - s.start_m for s in spans) == pytest.approx(1)
    children = {e.id: e for e in mesh.generation.generated_model.elements}
    assert children[spans[0].generated_element_id].releases_i == ("RX",)
    assert all(children[s.generated_element_id].rotation == 0.2 for s in spans)
    assert all(children[s.generated_element_id].stiffness_modifiers.axial == 0.8 for s in spans)
    assert all(not children[s.generated_element_id].releases_i for s in spans[1:])
    intensity = [
        load for load in mesh.generation.generated_model.loads if load.kind == "uniform_frame"
    ]
    assert len(intensity) == len(spans) and all(load.value == (3, 4, 5) for load in intensity)
    assert all(f.rendering_only for f in mesh.render_facets)


@pytest.mark.parametrize(
    "mutation,code",
    [
        ("outside", "MESH_OPENING_INVALID"),
        ("touch", "MESH_OPENING_INVALID"),
        ("zero", "MESH_OPENING_INVALID"),
        ("overlap", "MESH_OPENING_CONFLICT"),
        ("support", "MESH_OPENING_REFERENCE"),
        ("coincident", "MESH_COINCIDENT_IDS"),
        ("tilted", "MESH_DOMAIN_UNSUPPORTED"),
        ("crossed", "MESH_DOMAIN_UNSUPPORTED"),
        ("member", "MESH_DOMAIN_UNSUPPORTED"),
    ],
)
def test_rejects_invalid_geometry_and_opening_references(mutation, code):
    value = specimen(holes=True, mixed=mutation == "member")
    hole = value["elements"][0]["openings"][0]
    if mutation == "outside":
        hole["u_max_m"] = 1.2
    if mutation == "touch":
        hole["u_min_m"] = 0
    if mutation == "zero":
        hole["v_max_m"] = hole["v_min_m"]
    if mutation == "overlap":
        value["elements"][0]["openings"].append(dict(hole, id="other"))
    if mutation == "support":
        value["nodes"].append(dict(id="removed", coordinates=[0.4, 0.5, 0]))
        value["supports"].append(dict(node_id="removed", fixed_dofs=["UX"]))
    if mutation == "coincident":
        value["nodes"].append(dict(id="other", coordinates=[0, 0, 0]))
    if mutation == "tilted":
        value["nodes"][2]["coordinates"][2] = 0.1
    if mutation == "crossed":
        value["elements"][0]["node_ids"] = ["n0", "n2", "n1", "n3"]
    if mutation == "member":
        value["elements"][1]["node_ids"] = ["n0", "n2"]
    result = build_mesh(request(value))
    assert result.mesh is None
    assert code in {i.code for i in result.quality.issues}


def test_seed_version_budgets_and_unmeshed_hole_are_explicit():
    req = request(specimen(holes=True))
    mesh = generated(req)
    seeded = generated(request(specimen(holes=True), seed=123))
    assert seeded.mesh_hash != mesh.mesh_hash and seeded.nodes == mesh.nodes
    for budget in (dict(max_nodes=4), dict(max_elements=2), dict(topology_check_budget=2)):
        result = build_mesh(request(specimen(holes=True), **budget))
        assert result.mesh is None and any(
            "BUDGET" in i.code or "LIMIT" in i.code for i in result.quality.issues
        )
    result = compile_model(
        req.model,
        CompileRequest(
            revision_id=req.revision_id,
            revision_hash=content_hash(req.model),
            settings=mesh.compiler_settings,
        ),
    )
    assert result.model is None and "MESH_REQUIRED" in {i.code for i in result.report.issues}


def test_2d_existing_boundary_affine_source_uses_new_profile():
    mesh = generated(request(plane_source(), 0.4))
    assert mesh.generation.member_spans


def test_wall_pier_group_and_mpc_references_follow_descendants_without_new_constraints():
    from tests.r10_cases import wall_piers

    req = request(wall_piers(), 0.4)
    mesh = generated(req)
    derived = mesh.generation.generated_model
    assert derived.constraints == req.model.constraints and derived.supports == req.model.supports
    assert derived.building.stories == req.model.building.stories
    for index, pier in enumerate(derived.building.piers):
        expected = {
            e.generated_id for e in mesh.generation.element_sources if e.source_id == f"wall{index}"
        }
        assert set(pier.element_ids) == expected and len(expected) > 1
    assert set(derived.groups[0].entity_ids) == {*derived.building.piers[0].element_ids, "n0"}
    # Different cases/target size/version remain fully replayable frozen data.
    assert resolve_mesh(req.model, req.revision_id, content_hash(req.model), mesh) == derived


@pytest.mark.parametrize("change", ["crossing", "partial-supported", "overlap"])
def test_contact_topology_rejects_interior_crossing_unmatched_and_overlap(change):
    value = specimen()
    if change == "crossing":
        coordinates = [(0.5, -0.5, -0.5), (0.5, 0.5, -0.5), (0.5, 0.5, 0.5), (0.5, -0.5, 0.5)]
    elif change == "partial-supported":
        coordinates = [(0.2, 0, 0), (0.8, 0, 0), (0.8, 0, 1), (0.2, 0, 1)]
    else:
        coordinates = [(0.5, 0, 0), (1.5, 0, 0), (1.5, 1, 0), (0.5, 1, 0)]
    value["nodes"].extend(dict(id=f"extra{i}", coordinates=p) for i, p in enumerate(coordinates))
    value["elements"].append(
        dict(value["elements"][0], id="other", node_ids=[f"extra{i}" for i in range(4)])
    )
    result = build_mesh(request(value))
    if change == "partial-supported":
        assert result.mesh is not None, result.quality.issues
        assert any(len(e.plane_element_ids) == 2 for e in result.mesh.edges)
        return
    assert result.mesh is None and any(
        i.code in {"MESH_CROSSING_REGIONS", "MESH_UNMATCHED_BOUNDARY", "MESH_OVERLAPPING_CELLS"}
        for i in result.quality.issues
    )


def test_unmatched_explicit_faces_fail_instead_of_a_hidden_tie():
    value = specimen()
    value["nodes"].extend(
        [
            dict(id="station", coordinates=[0.5, 0, 0]),
            dict(id="a", coordinates=[0.5, 0, 0.5]),
            dict(id="c", coordinates=[0, 0, 0.5]),
        ]
    )
    # This face ends midway along an existing unsplit surface edge.
    value["elements"].append(
        dict(value["elements"][0], id="wall", node_ids=["n0", "station", "a", "c"])
    )
    req = request(value)
    req = req.model_copy(
        update=dict(
            settings=req.settings.model_copy(
                update=dict(
                    generator="explicit",
                    generator_version="explicit-cartesian/1",
                    target_size_m=None,
                    generation=None,
                )
            )
        )
    )
    result = build_mesh(req)
    assert result.mesh is None and any(i.code == "MESH_HANGING_NODE" for i in result.quality.issues)


def test_generated_wall_pier_reference_and_contract_budget_fail_as_quality_issues():
    from tests.r10_cases import wall_piers

    value = wall_piers(False)
    value["building"]["piers"][0]["element_ids"] = ["missing"]
    invalid = build_mesh(request(value, 0.4))
    assert invalid.mesh is None and any(
        i.code == "MESH_BUILDING_REFERENCE" for i in invalid.quality.issues
    )
    bounded = build_mesh(request(wall_piers(False), 0.0225))
    assert bounded.mesh is None and any(
        i.code == "MESH_RESOURCE_LIMIT" and i.entity_ids == ("pier1",)
        for i in bounded.quality.issues
    )


@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_2d_opening_body_force_and_outer_edge_traction_integrals(mode):
    from fea_backend.domain.plane import PlaneSolveRequest
    from fea_backend.solvers.native.plane import solve_plane
    from tests.contracts.test_r06_surfaces import imported

    value = imported(mode).model_dump(mode="json")
    value["elements"][0]["openings"] = [opening()]
    value["loads"] = [
        dict(
            id="body",
            kind="body_force",
            target_id="area:1",
            pattern_id="pattern:1",
            coordinate_system="global",
            value=[0.0, -100.0, 0.0],
        ),
        dict(
            id="edge",
            kind="edge_traction",
            target_id="area:1",
            pattern_id="pattern:1",
            coordinate_system="global",
            edge=1,
            value=[10.0, 0.0, 0.0],
        ),
    ]
    mesh = generated(request(value))
    model = mesh.generation.generated_model
    raw = solve_plane(
        PlaneSolveRequest(
            model=model, revision_id=mesh.revision_id, compiler=mesh.compiler_settings
        )
    )
    coords = {n.id: n.coordinates for n in model.nodes}
    force = [0.0, 0.0]
    moment = 0.0
    for entry in raw.dof_map.entries:
        assert entry.dof in {"UX", "UY"}
        reaction = raw.cases[0].reactions[entry.index]
        x, y, _ = coords[entry.node_id]
        if entry.dof == "UX":
            force[0] += reaction
            moment -= y * reaction
        else:
            force[1] += reaction
            moment += x * reaction
    # 0.1m thickness; .84m² retained material and first x-area moment .436m³.
    # Right edge: 10Pa*.1m*1m = 1N at y=.5m. No edge load is added to the hole.
    assert force == pytest.approx([-1.0, 8.4], abs=2e-8)
    assert moment == pytest.approx(4.86, abs=2e-8)
    record(
        f"body-edge-{mode}",
        dict(
            expected_force_N=[-1.0, 8.4],
            actual_force_N=force,
            expected_moment_Nm=4.86,
            actual_moment_Nm=moment,
            maximum_force_error_N=max(abs(a - b) for a, b in zip(force, [-1.0, 8.4], strict=True)),
            moment_error_Nm=abs(moment - 4.86),
            absolute_tolerance=2e-8,
            mesh_hash=mesh.mesh_hash,
        ),
    )
