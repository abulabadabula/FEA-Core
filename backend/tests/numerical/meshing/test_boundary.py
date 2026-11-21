"""Boundary topology, independent mixed patch checks and frozen member lineage."""

import copy

import pytest
from pydantic import ValidationError

from fea_backend.domain.mesh import AnalysisMesh
from fea_backend.domain.plane import PlaneCheckSettings, PlaneSolveRequest
from fea_backend.domain.serialization import digest
from fea_backend.postprocessing.plane import check_plane
from fea_backend.preprocessing.meshing import build_mesh, encoded
from fea_backend.solvers.native.plane import solve_plane
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from tests.numerical.meshing.test_binding import planned
from tests.numerical.meshing.test_binding import registry as registry
from tests.numerical.meshing.test_generation import request as rectangle_request


def source(kind="frame2d", mode="plane-stress", midpoint=True):
    value = benchmark_mixed("q4", mode, kind)
    value["loads"].append(
        dict(
            id="left",
            kind="edge_traction",
            pattern_id="p",
            target_id="e:0",
            edge=3,
            coordinate_system="global",
            value=[-1200, 0, 0],
        )
    )
    force = -12 * (0.91 if mode == "plane-strain" else 1)
    value["loads"].append(
        dict(
            id="balance",
            kind="nodal",
            pattern_id="p",
            target_id="a",
            force=[force, 0, 0],
            moment=[0, 0, 0],
        )
    )
    if midpoint:
        value["nodes"].append(dict(id="mid", coordinates=[0.3, 0, 0]))
    return value


def request(value=None, topology="plane4", target=0.25, **settings):
    return rectangle_request(
        value or source(), topology, target, generator_version="structured-boundary/1", **settings
    )


@pytest.mark.parametrize("kind", ["frame2d", "truss2d"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
@pytest.mark.parametrize("topology", ["plane3", "plane4"])
def test_affine_patch_and_boundary_station_dofs(kind, mode, topology):
    req = request(source(kind, mode), topology)
    before = req.model.model_dump_json()
    result = build_mesh(req)
    assert result.mesh is not None, result.quality.issues
    mesh = result.mesh
    model = mesh.generation.generated_model
    assert model.supports == req.model.supports
    assert {n.id for n in req.model.nodes} <= {n.id for n in model.nodes}
    shared = [edge for edge in mesh.edges if edge.member_element_ids]
    assert len(shared) == len(mesh.generation.member_spans)
    assert all(len(e.plane_element_ids) == len(e.member_element_ids) == 1 for e in shared)
    rz = {d.node_id for d in mesh.dof_map.entries if d.dof == "RZ"}
    member_nodes = {n for e in model.elements if e.kind == kind for n in e.node_ids}
    assert rz == (member_nodes if kind == "frame2d" else set())
    solve_req = PlaneSolveRequest(
        model=model, revision_id=req.revision_id, compiler=mesh.compiler_settings
    )
    raw = solve_plane(solve_req)
    assert (
        check_plane(solve_req, raw, PlaneCheckSettings(allow_mixed=True)).quality.status == "passed"
    )
    for plane in raw.plane_elements:
        for point in plane.points:
            assert point.stress == pytest.approx((1200, 0, 0), abs=2e-7)
            assert point.sigma_zz == pytest.approx(360 if mode == "plane-strain" else 0, abs=2e-7)
    for member in raw.members:
        for sample in member.cases[0].samples:
            assert sample.axial_force == pytest.approx(
                12 * (0.91 if mode == "plane-strain" else 1), abs=2e-8
            )
            assert sample.bending_moment == pytest.approx(0, abs=2e-8)
    assert req.model.model_dump_json() == before


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("release", ["i", "j", "both"])
def test_releases_only_original_outer_ends_and_distributed_intensity(reverse, release):
    value = source()
    member = value["elements"][-1]
    if reverse:
        member["node_ids"].reverse()
    for end in ("i", "j"):
        if end == release or release == "both":
            member[f"releases_{end}"] = ["RZ"]
    value["loads"].append(
        dict(
            id="q",
            kind="uniform_frame",
            target_id="member",
            pattern_id="p",
            coordinate_system="local",
            value=[13, -17, 0],
        )
    )
    mesh = build_mesh(request(value)).mesh
    assert mesh is not None
    generated = mesh.generation
    children = {e.id: e for e in generated.generated_model.elements}
    chain = sorted(generated.member_spans, key=lambda s: s.start_m)
    assert len(chain) > 2
    assert chain[0].start_m == 0 and chain[-1].end_m == 1
    for i, s in enumerate(chain):
        child = children[s.generated_element_id]
        assert child.releases_i == (("RZ",) if i == 0 and release in {"i", "both"} else ())
        assert child.releases_j == (
            ("RZ",) if i == len(chain) - 1 and release in {"j", "both"} else ()
        )
    copies = [load for load in generated.generated_model.loads if load.kind == "uniform_frame"]
    assert len(copies) == len(chain)
    assert all(load.value == (13, -17, 0) and load.coordinate_system == "local" for load in copies)
    assert children[chain[0].generated_element_id].node_ids[0] == ("b" if reverse else "a")


def test_source_member_breakpoints_and_point_moment_are_retained():
    value = source()
    value["sections"].append(dict(value["sections"][-1], id="stiff", Iz=2e-5))
    value["elements"][-1]["node_ids"] = ["a", "mid"]
    value["elements"].append(
        dict(id="other", kind="frame2d", node_ids=["mid", "b"], section_id="stiff")
    )
    value["loads"].append(
        dict(
            id="moment",
            kind="nodal",
            pattern_id="p",
            target_id="mid",
            force=[0, 0, 0],
            moment=[0, 0, 7],
        )
    )
    for target, q in (("member", 10), ("other", 20)):
        value["loads"].append(
            dict(
                id=f"q:{target}",
                kind="uniform_frame",
                target_id=target,
                pattern_id="p",
                coordinate_system="global",
                value=[0, -q, 0],
            )
        )
    result = build_mesh(request(value))
    assert result.mesh is not None, result.quality.issues
    g = result.mesh.generation
    loads = {v.generated_id: v.source_id for v in g.load_sources}
    parents = {v.generated_id: v.source_id for v in g.element_sources}
    for e in g.generated_model.elements:
        if e.kind == "frame2d":
            assert e.section_id == ("stiff" if parents[e.id] == "other" else "member:s")
    for load in g.generated_model.loads:
        if load.kind == "uniform_frame":
            assert loads[load.id] == f"q:{parents[load.target_id]}"
            assert load.value[1] == (-20 if parents[load.target_id] == "other" else -10)
    assert next(load for load in g.generated_model.loads if load.id == "moment").moment == (0, 0, 7)


@pytest.mark.parametrize(
    "mutation,code",
    [
        ("diagonal", "MESH_DOMAIN_UNSUPPORTED"),
        ("outside", "MESH_DOMAIN_UNSUPPORTED"),
        ("interior-node", "MESH_DOMAIN_UNSUPPORTED"),
        ("coincident", "MESH_DOMAIN_UNSUPPORTED"),
        ("duplicate", "DUPLICATE_ID"),
        ("missing-load-target", "REFERENCE_NOT_FOUND"),
    ],
)
def test_invalid_source_is_rejected_without_dropping_objects(mutation, code):
    value = source()
    if mutation == "diagonal":
        value["elements"][-1]["node_ids"] = ["a", "c"]
    elif mutation == "outside":
        value["nodes"].append(dict(id="outside", coordinates=[2, 0, 0]))
        value["elements"][-1]["node_ids"] = ["a", "outside"]
    elif mutation == "interior-node":
        value["nodes"][-1]["coordinates"] = [0.3, 0.4, 0]
    elif mutation == "coincident":
        value["nodes"].append(dict(id="duplicate", coordinates=[0, 0, 0]))
    elif mutation == "duplicate":
        value["elements"].append(copy.deepcopy(value["elements"][-1]))
    else:
        value["loads"][0]["target_id"] = "missing"
    result = build_mesh(request(value))
    assert result.mesh is None and code in {i.code for i in result.quality.issues}


@pytest.mark.parametrize(
    "settings",
    [dict(target=1e-300), dict(max_nodes=5), dict(max_elements=4), dict(topology_check_budget=1)],
)
def test_resource_limits_fail_closed(settings):
    result = build_mesh(request(**settings))
    assert result.mesh is None
    assert result.quality.issues[0].code in {"MESH_RESOURCE_LIMIT", "MESH_TOPOLOGY_BUDGET"}


def test_determinism_and_rehashed_invalid_span():
    value = source()
    first = build_mesh(request(value)).mesh
    for name in ("nodes", "elements", "loads", "sections"):
        value[name].reverse()
    assert build_mesh(request(value)).mesh == first
    data = first.model_dump(mode="json")
    data["generation"]["member_spans"][0]["end_m"] += 0.01
    data["mesh_hash"] = digest(encoded({k: v for k, v in data.items() if k != "mesh_hash"}))
    with pytest.raises(ValidationError, match="span|station"):
        AnalysisMesh.model_validate(data)


def test_extreme_station_weight_underflow_returns_quality_diagnostic():
    value = source()
    for node in value["nodes"]:
        node["coordinates"] = [coordinate * 1e100 for coordinate in node["coordinates"]]
    value["nodes"][-1]["coordinates"] = [1e-300, 0, 0]
    result = build_mesh(request(value, target=1e100))
    assert result.mesh is None and not result.quality.passed
    assert result.quality.issues[0].code == "MESH_DOMAIN_UNSUPPORTED"
    assert result.quality.issues[0].entity_ids == ("e:0",)
    assert "float64" in result.quality.issues[0].message


def test_frozen_plan_maps_original_member_stations_and_retains_both_sides(registry):
    mesh, plan, model, raw, bundle = planned(
        registry,
        request(),
        outputs=("plane_stress", "member_force", "member_displacement"),
    )
    rows = [r for r in bundle.fields if r.field == "member_force"]
    assert rows and {r.entity_id for r in rows} == {"member"}
    assert min(r.station for r in rows) == 0 and max(r.station for r in rows) == 1
    midpoint = [r for r in rows if r.station == 0.3]
    assert {r.side for r in midpoint} == {"left", "right"}
    assert len({r.subelement_id for r in midpoint}) == 2
    assert all(r.components[0] == pytest.approx(12, abs=2e-8) for r in rows)
    assert all(
        e.member_span_m is not None for e in plan.execution.mesh.elements if e.source_id == "member"
    )
    assert bundle.quality == "passed" and plan.revision_hash == mesh.revision_hash


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("target", [0.5, 0.25, 0.125])
@pytest.mark.parametrize("support", ["cantilever", "released-tip", "simple"])
def test_split_member_subsystem_against_independent_euler_bernoulli(reverse, target, support):
    from fea_backend.domain.compilation import CompileRequest
    from fea_backend.domain.models import CanonicalModel
    from fea_backend.domain.serialization import content_hash
    from fea_backend.preprocessing.compiler import compile_model
    from fea_backend.solvers.native.kernel import solve

    value = source(midpoint=False)
    value["supports"] = [dict(node_id="a", fixed_dofs=["UX", "UY", "RZ"])]
    if support == "simple":
        value["supports"].append(dict(node_id="b", fixed_dofs=["UY", "RZ"]))
    elif support == "released-tip":
        value["supports"].append(dict(node_id="b", fixed_dofs=["RZ"]))
    member = value["elements"][-1]
    if reverse:
        member["node_ids"].reverse()
    if support == "simple":
        member.update(releases_i=["RZ"], releases_j=["RZ"])
    elif support == "released-tip":
        member["releases_i" if reverse else "releases_j"] = ["RZ"]
    value["loads"] = [
        dict(
            id="q",
            kind="uniform_frame",
            target_id="member",
            pattern_id="p",
            coordinate_system="global",
            value=[0, -1000, 0],
        )
    ]
    req = request(value, target=target)
    result = build_mesh(req)
    assert result.mesh is not None, result.quality.issues
    data = result.mesh.generation.generated_model.model_dump(mode="json")
    # Test-only extraction isolates the actual generated member chain from membrane
    # stiffness, permitting comparison to a closed-form beam solution.
    data["elements"] = [e for e in data["elements"] if e["kind"] == "frame2d"]
    used = {n for e in data["elements"] for n in e["node_ids"]}
    data["nodes"] = [n for n in data["nodes"] if n["id"] in used]
    model = CanonicalModel.model_validate(data)
    compiled = compile_model(
        model, CompileRequest(revision_id=req.revision_id, revision_hash=content_hash(model))
    ).model
    assert compiled is not None
    response = solve(compiled, ("case:1",))
    point = next(
        n for n in compiled.nodes if n.coordinates[0] == (0.5 if support == "simple" else 1)
    )
    dof = next(
        d.index for d in compiled.dof_map.entries if d.node_id == point.source_id and d.dof == "UY"
    )
    expected = (
        -5 * 1000 / (384 * 200e9 * 1e-5) if support == "simple" else -1000 / (8 * 200e9 * 1e-5)
    )
    assert response.displacements[dof, 0] == pytest.approx(expected, rel=2e-10, abs=1e-13)


@pytest.mark.parametrize("rotation", range(4))
def test_member_on_shared_interface_and_across_multiple_region_edges(rotation):
    from tests.numerical.meshing.test_explicit import grid

    value = grid(2, 1)
    value["sections"].append(dict(id="beam:s", kind="frame2d", material_id="m", A=0.01, Iz=1e-5))
    # This fixture uses n:i:j source IDs. One beam follows a complete shared edge,
    # another spans both bottom region edges, crossing their common original node.
    value["elements"].extend(
        [
            dict(id="interface", kind="frame2d", node_ids=["n:1:0", "n:1:1"], section_id="beam:s"),
            dict(id="bottom", kind="frame2d", node_ids=["n:0:0", "n:2:0"], section_id="beam:s"),
        ]
    )
    ids = value["elements"][1]["node_ids"]
    value["elements"][1]["node_ids"] = ids[rotation:] + ids[:rotation]
    result = build_mesh(request(value, target=0.2))
    assert result.mesh is not None, result.quality.issues
    mesh = result.mesh
    interface = [e for e in mesh.edges if len(e.plane_element_ids) == 2 and e.member_element_ids]
    assert len(interface) == 5
    assert all(len(e.member_element_ids) == 1 for e in interface)
    bottom = [s for s in mesh.generation.member_spans if s.source_element_id == "bottom"]
    assert bottom[0].start_m == 0 and bottom[-1].end_m == 2


def test_original_member_signed_envelopes_keep_child_and_left_right_identity(registry):
    value = source()
    value["load_cases"].append(
        dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
    )
    _, _, _, _, bundle = planned(
        registry,
        request(value),
        cases=("case:1", "case:2"),
        outputs=("member_force",),
        post=dict(envelopes=[dict(id="env", case_ids=["case:1", "case:2"])]),
    )
    rows = [
        r
        for r in bundle.normalization.envelopes
        if r.field == "member_force" and r.component == "N"
    ]
    assert rows and {r.entity_id for r in rows} == {"member"}
    assert len({(r.subelement_id, r.station, r.side) for r in rows}) == len(rows)
    assert {r.side for r in rows if r.station == 0.3} == {"left", "right"}
    assert all(
        r.minimum.value == pytest.approx(-6, abs=2e-8)
        and r.maximum.value == pytest.approx(12, abs=2e-8)
        for r in rows
    )
