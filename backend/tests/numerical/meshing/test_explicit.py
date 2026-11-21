"""Independent explicit cell geometry, compatible topology and mapping checks."""

import copy
import json
from uuid import UUID

import pytest
from pydantic import ValidationError

from fea_backend.domain.mesh import AnalysisMesh, MeshRequest, MeshSettings
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import canonical_bytes, content_hash, digest
from fea_backend.preprocessing.meshing import build_mesh, encoded, mesh_hash
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from fea_backend.solvers.native.plane_verification import benchmark_model


def grid(nx=2, ny=1, skip=(), triangles=False):
    value = benchmark_model()
    value["loads"] = []
    value["nodes"] = []
    value["elements"] = []
    used = set()
    for i in range(nx):
        for j in range(ny):
            if (i, j) in skip:
                continue
            ids = (f"n:{i}:{j}", f"n:{i + 1}:{j}", f"n:{i + 1}:{j + 1}", f"n:{i}:{j + 1}")
            cells = (
                (ids,) if not triangles else ((ids[0], ids[1], ids[2]), (ids[0], ids[2], ids[3]))
            )
            for k, cell in enumerate(cells):
                value["elements"].append(
                    dict(
                        id=f"e:{i}:{j}:{k}",
                        kind="surface",
                        formulation="plane-stress",
                        node_ids=cell,
                        section_id="s",
                    )
                )
            used.update(ids)
    for i in range(nx + 1):
        for j in range(ny + 1):
            key = f"n:{i}:{j}"
            if key in used:
                value["nodes"].append(dict(id=key, coordinates=[i, j, 0]))
    value["supports"] = [
        dict(node_id="n:0:0", fixed_dofs=["UX", "UY"]),
        dict(node_id=f"n:0:{ny}", fixed_dofs=["UX"]),
    ]
    return value


def request(value=None, **settings):
    return MeshRequest(
        model=CanonicalModel.model_validate(value or benchmark_model()),
        revision_id=UUID(int=21),
        settings=MeshSettings.model_validate(settings),
    )


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_explicit_element_metrics_render_namespace_and_bidirectional_maps(topology, mode):
    r = build_mesh(request(benchmark_model(topology, mode)))
    m = r.mesh
    assert m is not None and r.quality.passed and not r.quality.analysis_ready
    assert AnalysisMesh.model_validate_json(m.model_dump_json()) == m and m.mesh_hash == mesh_hash(
        m
    )
    assert sum(c.area_m2 for c in r.quality.cells) == pytest.approx(1)
    assert all(
        c.minimum_scaled_jacobian == pytest.approx(0.5 if topology == "cst" else 0.25)
        for c in r.quality.cells
    )
    assert len(m.elements) == (2 if topology == "cst" else 1) and len(m.render_facets) == 2
    assert all(f.rendering_only and f.render_id.startswith("render:") for f in m.render_facets)
    assert not {e.analysis_id for e in m.elements} & {f.render_id for f in m.render_facets}
    for e in m.elements:
        mapping = next(
            x
            for x in m.source_map
            if x.entity_kind == "element" and x.source_entity_id == e.source_id
        )
        assert mapping.analysis_entity_ids == (e.analysis_id,) and len(
            mapping.render_entity_ids
        ) == (1 if topology == "cst" else 2)
    for node in m.nodes:
        owners = next(x for x in m.node_owners if x.analysis_node_id == node.analysis_id)
        assert owners.source_node_id == node.source_id
        assert set(owners.analysis_element_ids) == {
            e.analysis_id for e in m.elements if node.solver_index in e.node_indices
        }


@pytest.mark.parametrize("triangles", [False, True])
def test_shared_edges_have_two_opposite_cell_owners_and_same_fe_nodes(triangles):
    m = build_mesh(request(grid(triangles=triangles))).mesh
    assert m is not None and len(m.quality.connected_components) == 1
    shared = [e for e in m.edges if len(e.plane_element_ids) == 2]
    assert len(shared) == (3 if triangles else 1)
    for edge in shared:
        for owner in edge.plane_element_ids:
            e = next(e for e in m.elements if e.analysis_id == owner)
            assert set(edge.node_ids) <= {m.nodes[i].analysis_id for i in e.node_indices}


@pytest.mark.parametrize("kind", ["frame2d", "truss2d"])
def test_boundary_member_shares_translation_nodes_without_inventing_rotations(kind):
    value = benchmark_mixed("q4", "plane-stress", kind)
    m = build_mesh(request(value)).mesh
    assert m is not None
    edge = next(e for e in m.edges if e.member_element_ids)
    assert len(edge.plane_element_ids) == len(edge.member_element_ids) == 1
    assert len(m.render_members) == 1 and m.render_members[0].rendering_only
    member_map = next(x for x in m.source_map if x.source_entity_id == "member")
    assert member_map.render_entity_ids == (m.render_members[0].render_id,)
    rz = {d.node_id for d in m.dof_map.entries if d.dof == "RZ"}
    assert rz == ({"a", "b"} if kind == "frame2d" else set())


def test_deterministic_permutations_negative_zero_and_immutable_source():
    value = grid(triangles=True)
    r = request(value)
    before = r.model.model_dump_json()
    a = build_mesh(r)
    shuffled = copy.deepcopy(value)
    for key in ("nodes", "elements", "materials", "sections"):
        shuffled[key].reverse()
    shuffled["nodes"][0]["coordinates"][2] = -0.0
    b = build_mesh(request(shuffled))
    assert a == b and r.model.model_dump_json() == before
    assert content_hash(r.model) == a.mesh.revision_hash
    assert canonical_bytes(r.model) == canonical_bytes(request(shuffled).model)


@pytest.mark.parametrize(
    "setting", [dict(seed=3), dict(maximum_aspect_ratio=900.0), dict(relative_tolerance=1e-9)]
)
def test_settings_invalidate_cache_without_remeshing(setting):
    a = build_mesh(request()).mesh
    b = build_mesh(request(**setting)).mesh
    assert a.cache_key != b.cache_key and a.mesh_hash != b.mesh_hash
    assert a.nodes == b.nodes and a.render_facets == b.render_facets
    assert b.seed_effect == "not_used_for_explicit_mesh"


@pytest.mark.parametrize(
    "setting",
    [
        dict(generator="generate"),
        dict(generator_version="explicit-planar/2"),
        dict(target_size_m=0.1),
    ],
)
def test_generation_unknown_version_and_sizes_are_explicitly_disabled(setting):
    result = build_mesh(request(**setting))
    assert result.mesh is None and not result.quality.passed
    assert result.quality.issues[0].code == "UNSUPPORTED_FEATURE"
    assert result.quality.cache_key != build_mesh(request()).quality.cache_key


@pytest.mark.parametrize("scale", [1e-5, 1.0, 1e5])
def test_scale_aware_area_and_shape_metrics(scale):
    value = benchmark_model()
    for n in value["nodes"]:
        n["coordinates"] = [v * scale for v in n["coordinates"]]
    m = build_mesh(request(value)).mesh
    assert m is not None
    assert m.quality.cells[0].area_m2 == pytest.approx(scale**2)
    assert m.quality.cells[0].minimum_scaled_jacobian == pytest.approx(0.25)
    assert m.quality.cells[0].aspect_ratio == pytest.approx(1)


def test_large_survey_offset_preserves_local_quality():
    value = benchmark_model()
    for n in value["nodes"]:
        n["coordinates"] = [n["coordinates"][0] + 1e9, n["coordinates"][1] - 1e9, 0]
    m = build_mesh(request(value)).mesh
    assert m is not None and m.quality.cells[0].area_m2 == pytest.approx(1)
    assert m.quality.effective_tolerance_m >= 8 * __import__("math").ulp(1e9)


@pytest.mark.parametrize(
    "damage",
    [
        "clockwise",
        "concave",
        "zero_length",
        "duplicate_cell",
        "coincident",
        "unused",
        "aspect",
    ],
)
def test_invalid_geometry_and_ambiguous_ids_never_produce_mesh(damage):
    value = grid(1, 1)
    if damage == "clockwise":
        value["elements"][0]["node_ids"] = value["elements"][0]["node_ids"][::-1]
    elif damage == "concave":
        next(n for n in value["nodes"] if n["id"] == "n:1:1")["coordinates"] = [0.2, 0.2, 0]
    elif damage == "nonplanar":
        value["nodes"][0]["coordinates"][2] = 0.01
    elif damage == "zero_length":
        value["nodes"][1]["coordinates"] = value["nodes"][0]["coordinates"][:]
    elif damage == "duplicate_cell":
        value["elements"].append({**value["elements"][0], "id": "duplicate"})
    elif damage in {"coincident", "unused"}:
        value["nodes"].append(
            dict(id="extra", coordinates=[0, 0, 0] if damage == "coincident" else [2, 2, 0])
        )
    else:
        for n in value["nodes"]:
            n["coordinates"][1] *= 1e-4
    result = build_mesh(request(value))
    assert result.mesh is None and not result.quality.passed and result.quality.issues
    assert any(i.entity_ids for i in result.quality.issues)


def test_hanging_node_on_unsplit_cell_edge_is_rejected():
    value = grid(2, 2)
    value["elements"] = [e for e in value["elements"] if not e["id"].startswith("e:0:")]
    value["elements"].append(
        dict(
            id="left",
            kind="surface",
            formulation="plane-stress",
            section_id="s",
            node_ids=["n:0:0", "n:1:0", "n:1:2", "n:0:2"],
        )
    )
    value["nodes"] = [n for n in value["nodes"] if n["id"] != "n:0:1"]
    r = build_mesh(request(value))
    assert r.mesh is None and any(i.code == "MESH_HANGING_NODE" for i in r.quality.issues)


@pytest.mark.parametrize("contained", [False, True])
def test_overlap_and_nested_cells_are_not_accepted_as_connected(contained):
    value = grid(1, 1)
    for k, (x, y) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        value["nodes"].append(
            dict(
                id=f"x:{k}",
                coordinates=[
                    0.25 + x * (0.5 if contained else 1),
                    0.25 + y * (0.5 if contained else 1),
                    0,
                ],
            )
        )
    value["elements"].append(
        dict(
            id="overlap",
            kind="surface",
            formulation="plane-stress",
            section_id="s",
            node_ids=[f"x:{k}" for k in range(4)],
        )
    )
    value["supports"].extend(
        [dict(node_id="x:0", fixed_dofs=["UX", "UY"]), dict(node_id="x:3", fixed_dofs=["UX"])]
    )
    r = build_mesh(request(value))
    assert r.mesh is None and any(i.code == "MESH_OVERLAPPING_CELLS" for i in r.quality.issues)


def test_explicit_concave_union_valid_but_hole_not_enabled():
    concave = build_mesh(request(grid(2, 2, skip={(1, 1)})))
    assert concave.mesh is not None and sum(
        c.area_m2 for c in concave.quality.cells
    ) == pytest.approx(3)
    hole = build_mesh(request(grid(3, 3, skip={(1, 1)})))
    assert hole.mesh is None and any(
        i.code == "MESH_HOLES_UNSUPPORTED" for i in hole.quality.issues
    )


def test_disconnected_components_are_reported_without_auto_connection():
    value = grid(3, 1, skip={(1, 0)})
    value["supports"].extend(
        [dict(node_id="n:2:0", fixed_dofs=["UX", "UY"]), dict(node_id="n:2:1", fixed_dofs=["UX"])]
    )
    result = build_mesh(request(value))
    assert result.mesh is not None and len(result.quality.connected_components) == 2
    assert not result.quality.stability_checked


@pytest.mark.parametrize("crossing", [False, True])
def test_embedded_and_crossing_members_require_future_interface(crossing):
    value = grid(1, 1)
    value["sections"].append(dict(id="beam", kind="frame2d", material_id="m", A=0.01, Iz=1e-5))
    ends = ["n:0:0", "n:1:1"]
    if crossing:
        value["nodes"].extend(
            [dict(id="out:i", coordinates=[-1, 0.5, 0]), dict(id="out:j", coordinates=[2, 0.5, 0])]
        )
        ends = ["out:i", "out:j"]
        value["supports"].append(dict(node_id="out:i", fixed_dofs=["UX", "UY", "RZ"]))
    value["elements"].append(dict(id="beam:e", kind="frame2d", section_id="beam", node_ids=ends))
    r = build_mesh(request(value))
    assert r.mesh is None and any(
        i.code == "MESH_EMBEDDED_MEMBER_UNSUPPORTED" for i in r.quality.issues
    )


def test_topology_budget_failure_cannot_be_a_passed_partial_scan():
    r = build_mesh(request(grid(2, 2), topology_check_budget=1))
    assert r.mesh is None and not r.quality.topology_complete
    assert any("BUDGET" in i.code or "LIMIT" in i.code for i in r.quality.issues)


@pytest.mark.parametrize("damage", ["hash", "render_node", "render_source", "reverse"])
def test_mesh_dto_detects_mapping_and_content_tampering(damage):
    m = build_mesh(request()).mesh
    data = m.model_dump(mode="json")
    if damage == "hash":
        data["nodes"][0]["coordinates"][0] += 1
    else:
        if damage == "render_node":
            data["render_facets"][0]["analysis_node_ids"][0] = "render:facet:0"
        elif damage == "render_source":
            data["render_facets"][0]["source_entity_id"] = "unknown"
        else:
            data["node_owners"][0]["source_node_id"] = "unknown"
        data["mesh_hash"] = digest(encoded({k: v for k, v in data.items() if k != "mesh_hash"}))
    with pytest.raises(ValidationError):
        AnalysisMesh.model_validate(data)


def test_cli_success_failure_and_deterministic_json(tmp_path, capsys):
    from fea_backend.cli import main

    path = tmp_path / "mesh.json"
    path.write_text(request().model_dump_json())
    assert main(["mesh-check", str(path)]) == 0
    first = capsys.readouterr().out
    assert main(["mesh-check", str(path)]) == 0 and capsys.readouterr().out == first
    path.write_text(request(generator="generate").model_dump_json())
    assert main(["mesh-check", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["mesh"] is None
    assert main(["mesh-check", str(path) + "missing"]) == 2


def test_nonplanar_source_is_rejected_at_canonical_request_boundary():
    value = grid(1, 1)
    value["nodes"][0]["coordinates"][2] = 0.01
    with pytest.raises(ValidationError, match="COORDINATE_SYSTEM"):
        request(value)


@pytest.mark.parametrize("topology", ["cst", "q4"])
def test_explicit_mesh_mapping_preserves_m20_body_force_convergence(topology):
    from fea_backend.domain.plane import PlaneSolveRequest
    from fea_backend.solvers.native.plane import solve_plane
    from tests.numerical.plane2d.test_frozen_loads import frozen_request

    errors = []
    for n in (2, 4, 8):
        value = frozen_request(topology=topology, n=n, nu=0.0)
        value["model"]["loads"] = []
        value["model"]["gravity"] = [2.0, 0.0, 0.0]
        value["model"]["load_patterns"][0]["self_weight_multiplier"] = 1
        req = request(value["model"])
        m = build_mesh(req).mesh
        assert m is not None
        raw = solve_plane(
            PlaneSolveRequest(
                model=req.model, revision_id=req.revision_id, compiler=m.compiler_settings
            )
        )
        assert raw.compiled_hash == m.compiled_hash
        ux = {
            d.node_id: raw.cases[0].displacements[d.index]
            for d in raw.dof_map.entries
            if d.dof == "UX"
        }
        error = (
            sum(
                (
                    0.5 * (ux[f"n:{i}:0"] + ux[f"n:{i + 1}:0"])
                    - 2000 / 200e9 * ((i + 0.5) / n - 0.5 * ((i + 0.5) / n) ** 2)
                )
                ** 2
                / n
                for i in range(n)
            )
            ** 0.5
        )
        errors.append(error)
        for point in raw.plane_elements:
            assert point.entity_id in {e.source_id for e in m.elements}
    assert errors[1] < 0.6 * errors[0] and errors[2] < 0.6 * errors[1]


def test_exterior_member_anchor_maps_plane_node_and_render_line():
    from tests.numerical.plane2d.test_mixed_quality import cantilever

    m = build_mesh(request(cantilever()["model"])).mesh
    assert m is not None and len(m.render_members) == 1
    tip = next(x for x in m.source_map if x.entity_kind == "node" and x.source_entity_id == "tip")
    anchor = next(
        x for x in m.source_map if x.entity_kind == "node" and x.source_entity_id == "n:1:1"
    )
    assert tip.render_entity_ids == (m.render_members[0].render_id,)
    assert (
        m.render_members[0].render_id in anchor.render_entity_ids
        and len(anchor.render_entity_ids) > 1
    )
