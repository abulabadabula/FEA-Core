"""Independent generated topology, load conservation, provenance and M20 numerics."""

import copy
import json
import math
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from fea_backend.cli import main
from fea_backend.domain.mesh import AnalysisMesh, MeshBuildResult, MeshRequest
from fea_backend.domain.plane import PlaneSolveRequest
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.postprocessing.plane import check_plane
from fea_backend.preprocessing.meshing import build_mesh, encoded
from fea_backend.solvers.native.plane import solve_plane
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from fea_backend.solvers.native.plane_verification import benchmark_model
from tests.numerical.meshing.test_explicit import grid

ROOT = Path(__file__).resolve().parents[3]


def source(mode="plane-stress"):
    value = benchmark_model("q4", mode)
    # Balanced physical edge tractions make affine stress an exact solution with
    # point supports. No inferred edge restraints are added at generated nodes.
    value["loads"].append(dict(value["loads"][0], id="left", edge=3, value=[-1200, 0, 0]))
    return value


def request(value=None, topology="plane4", target=0.5, **overrides):
    settings = dict(
        generator="generate",
        generator_version="structured-rectangle/1",
        target_size_m=target,
        generation=dict(output_topology=topology),
    )
    settings.update(overrides)
    return MeshRequest.model_validate(
        dict(model=value or source(), revision_id=str(UUID(int=212)), settings=settings)
    )


def solve(mesh):
    req = PlaneSolveRequest(
        model=mesh.generation.generated_model,
        revision_id=mesh.revision_id,
        compiler=mesh.compiler_settings,
    )
    raw = solve_plane(req)
    assert raw.compiled_hash == mesh.compiled_hash
    assert check_plane(req, raw).quality.status == "passed"
    return raw


@pytest.mark.parametrize("topology", ["plane3", "plane4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
@pytest.mark.parametrize("target", [0.75, 0.4, 0.25])
def test_generated_affine_patch_with_independent_stress_and_original_point_supports(
    topology, mode, target
):
    req = request(source(mode), topology, target)
    before = req.model.model_dump_json()
    result = build_mesh(req)
    assert result.quality.passed and result.mesh is not None
    mesh = result.mesh
    assert content_hash(mesh.generation.source_model) == content_hash(req.model)
    assert mesh.revision_hash == content_hash(req.model)
    assert mesh.generation.generated_model_hash != mesh.revision_hash
    assert mesh.generation.generated_model.supports == req.model.supports
    assert not result.quality.analysis_ready and not result.quality.stability_checked
    assert max(c.maximum_edge_m for c in mesh.quality.cells) <= target * (1 + 1e-12)
    assert {e.kind for e in mesh.elements} == {topology}
    assert all(
        o.source_node_id is None for o in mesh.node_owners if o.source_node_id not in set("abcd")
    )
    constrained = {d.node_id for d in mesh.dof_map.entries if d.prescribed_value is not None}
    assert constrained == {"a", "d"}
    raw = solve(mesh)
    for element in raw.plane_elements:
        for point in element.points:
            assert point.stress == pytest.approx((1200, 0, 0), abs=2e-7)
            assert point.sigma_zz == pytest.approx(360 if mode == "plane-strain" else 0, abs=2e-7)
    assert req.model.model_dump_json() == before


@pytest.mark.parametrize("rotation", range(4))
def test_adjacent_rectangles_share_identical_fe_nodes_edges_and_many_to_many_lineage(rotation):
    value = grid(2, 1)
    ids = value["elements"][1]["node_ids"]
    value["elements"][1]["node_ids"] = ids[rotation:] + ids[:rotation]
    mesh = build_mesh(request(value, target=0.2)).mesh
    assert mesh is not None
    source_ids = {e["id"] for e in value["elements"]}
    interface = [o for o in mesh.node_owners if set(o.source_element_ids) == source_ids]
    assert len(interface) == 6
    assert sum(len(e.plane_element_ids) == 2 for e in mesh.edges) > 5
    maps = [m for m in mesh.source_map if m.entity_kind == "element"]
    assert len(maps) == 2 and all(len(m.analysis_entity_ids) > 1 for m in maps)
    assert len(set(maps[0].analysis_node_ids) & set(maps[1].analysis_node_ids)) == 6
    assert {m.source_entity_id for m in maps} == source_ids
    assert {f.source_entity_id for f in mesh.render_facets} == source_ids


def test_nodal_load_body_density_edge_resultants_and_moments_are_conserved():
    value = source()
    value["loads"].extend(
        [
            dict(
                id="body",
                kind="body_force",
                pattern_id="p",
                target_id="e:0",
                coordinate_system="global",
                value=[17, -23, 0],
            ),
            dict(
                id="point",
                kind="nodal",
                pattern_id="p",
                target_id="c",
                force=[3, -5, 0],
                moment=[0, 0, 0],
            ),
        ]
    )
    mesh = build_mesh(request(value, topology="plane3", target=0.3)).mesh
    assert mesh is not None
    model = mesh.generation.generated_model
    nodes = {n.id: n.coordinates for n in model.nodes}
    elements = {e.id: e for e in model.elements}
    nodal = [v for v in model.loads if v.kind == "nodal"]
    assert len(nodal) == 1 and nodal[0].force == (3, -5, 0) and nodal[0].target_id == "c"
    body = [v for v in model.loads if v.kind == "body_force"]
    assert len(body) == len(model.elements) and all(v.value == (17, -23, 0) for v in body)
    assert sum(c.area_m2 for c in mesh.quality.cells) == pytest.approx(1)
    load_sources = {v.generated_id: v.source_id for v in mesh.generation.load_sources}
    resultants = {"t": [0.0, 0.0, 0.0], "left": [0.0, 0.0, 0.0]}
    for load in model.loads:
        if load.kind != "edge_traction":
            continue
        e = elements[load.target_id]
        a, b = nodes[e.node_ids[load.edge]], nodes[e.node_ids[(load.edge + 1) % len(e.node_ids)]]
        length = math.dist(a, b)
        fx, fy = (load.value[i] * length * 0.1 for i in (0, 1))
        row = resultants[load_sources[load.id]]
        row[0] += fx
        row[1] += fy
        row[2] += (a[0] + b[0]) * 0.5 * fy - (a[1] + b[1]) * 0.5 * fx
    assert resultants["t"] == pytest.approx([120, 0, -60])
    assert resultants["left"] == pytest.approx([-120, 0, 60])
    assert {v.generated_id for v in mesh.generation.load_sources} == {v.id for v in model.loads}


def test_determinism_cache_controls_negative_zero_and_source_immutability():
    req = request()
    first = build_mesh(req).mesh
    value = req.model.model_dump(mode="json")
    for name in ("nodes", "elements", "loads", "materials", "sections"):
        value[name].reverse()
    value["nodes"][0]["coordinates"][2] = -0.0
    assert build_mesh(request(value)).mesh == first
    changed = [
        build_mesh(request(target=0.25)).mesh,
        build_mesh(request(seed=1)).mesh,
        build_mesh(request(topology="plane3")).mesh,
    ]
    assert all(
        m is not None and m.cache_key != first.cache_key and m.mesh_hash != first.mesh_hash
        for m in changed
    )
    assert build_mesh(req).mesh == first


@pytest.mark.parametrize("scale,offset", [(1e-5, 0.0), (1.0, 1e9), (1e5, 0.0)])
def test_generated_coordinate_provenance_at_small_large_and_survey_scales(scale, offset):
    value = source()
    for node in value["nodes"]:
        node["coordinates"] = [
            offset + node["coordinates"][0] * scale,
            offset + node["coordinates"][1] * scale,
            0,
        ]
    mesh = build_mesh(request(value, target=scale / 2)).mesh
    assert mesh is not None and len(mesh.nodes) == 9
    assert sum(c.area_m2 for c in mesh.quality.cells) == pytest.approx(scale * scale, rel=1e-12)
    assert any(len(row.weights) == 4 for row in mesh.generation.node_interpolation)


def test_generated_concave_union_of_rectangles_is_supported_without_filling_the_void():
    value = grid(2, 2, skip={(1, 1)})
    mesh = build_mesh(request(value, target=0.5)).mesh
    assert mesh is not None and len(mesh.elements) == 12
    assert sum(c.area_m2 for c in mesh.quality.cells) == pytest.approx(3)
    assert not any(1 < n.coordinates[0] < 2 and 1 < n.coordinates[1] < 2 for n in mesh.nodes)


def test_shared_generated_interface_preserves_material_discontinuity_and_analytical_extension():
    value = grid(2, 1)
    value["materials"][0]["nu"] = 0
    value["materials"].append(dict(id="soft", E=100e9, nu=0))
    value["sections"].append(
        dict(
            id="soft:s", kind="surface", material_id="soft", thickness=0.1, behavior="plane-stress"
        )
    )
    value["elements"][1]["section_id"] = "soft:s"
    value["loads"] = [
        dict(
            id=name,
            kind="edge_traction",
            pattern_id="p",
            target_id=target,
            edge=edge,
            coordinate_system="global",
            value=[force, 0, 0],
        )
        for name, target, edge, force in (
            ("left", "e:0:0:0", 3, -1200),
            ("right", "e:1:0:0", 1, 1200),
        )
    ]
    mesh = build_mesh(request(value, target=0.5)).mesh
    assert mesh is not None and {e.section.material_id for e in mesh.elements} == {"m", "soft"}
    raw = solve(mesh)
    for cell in raw.plane_elements:
        assert all(p.stress == pytest.approx((1200, 0, 0), abs=2e-7) for p in cell.points)
    index = next(d.index for d in raw.dof_map.entries if d.node_id == "n:2:0" and d.dof == "UX")
    assert raw.cases[0].displacements[index] == pytest.approx(
        1200 / 200e9 + 1200 / 100e9, rel=1e-10
    )


@pytest.mark.parametrize(
    "variant",
    [
        "version",
        "missing-size",
        "tiny-size",
        "cells",
        "nodes",
        "budget",
        "triangle",
        "skew",
        "member",
        "hole",
        "group",
    ],
)
def test_generation_rejects_unsupported_or_incomplete_work_without_mesh(variant):
    value = source()
    settings = {}
    expected = "UNSUPPORTED_FEATURE"
    if variant == "version":
        settings["generator_version"] = "structured-rectangle/99"
    elif variant == "missing-size":
        settings["target_size_m"] = None
    elif variant == "tiny-size":
        settings["target_size_m"] = 1e-320
        expected = "MESH_RESOURCE_LIMIT"
    elif variant == "cells":
        settings["max_elements"] = 2
        expected = "MESH_RESOURCE_LIMIT"
    elif variant == "nodes":
        settings["max_nodes"] = 5
        expected = "MESH_RESOURCE_LIMIT"
    elif variant == "budget":
        settings["topology_check_budget"] = 1
        expected = "MESH_TOPOLOGY_BUDGET"
    elif variant == "triangle":
        value = benchmark_model("cst")
    elif variant == "skew":
        value["nodes"][2]["coordinates"] = [1.2, 1, 0]
        expected = "MESH_DOMAIN_UNSUPPORTED"
    elif variant == "member":
        value = benchmark_mixed("q4", "plane-stress")
    elif variant == "hole":
        value = grid(3, 3, skip={(1, 1)})
        expected = "MESH_HOLES_UNSUPPORTED"
    elif variant == "group":
        value["groups"] = [dict(id="g", name="group", entity_ids=["e:0"])]
    before = copy.deepcopy(value)
    result = build_mesh(request(value, **settings))
    assert not result.quality.passed and result.mesh is None
    assert expected in {i.code for i in result.quality.issues}
    assert value == before


@pytest.mark.parametrize("variant", ["weights", "coordinates", "parent", "loads", "source"])
def test_rehashed_generated_provenance_tampering_is_rejected(variant):
    value = build_mesh(request()).mesh.model_dump(mode="json")
    generated = value["generation"]
    if variant == "weights":
        row = next(r for r in generated["node_interpolation"] if len(r["weights"]) == 2)
        row["weights"] = [0.25, 0.75]
    elif variant == "coordinates":
        value["nodes"][0]["coordinates"][0] += 0.2
    elif variant == "parent":
        generated["element_sources"][0]["source_id"] = "unknown"
    elif variant == "loads":
        generated["load_sources"].pop()
    else:
        generated["source_model"]["materials"][0]["E"] *= 2
    value["mesh_hash"] = digest(encoded({k: v for k, v in value.items() if k != "mesh_hash"}))
    with pytest.raises(ValidationError):
        AnalysisMesh.model_validate(value)


def test_historical_explicit_mesh_content_hashes_remain_readable():
    files = list((ROOT / "examples/explicit-mesh").glob("*.mesh-result.json"))
    assert len(files) == 6
    for path in files:
        mesh = MeshBuildResult.model_validate_json(path.read_text(encoding="utf-8")).mesh
        assert mesh is not None and mesh.generation is None
        assert "generation" not in mesh.model_dump(mode="json")
        assert "generation" not in mesh.settings.model_dump(mode="json")


def test_generated_cli_roundtrip_and_invalid_version(tmp_path, capsys):
    path = tmp_path / "request.json"
    path.write_text(request().model_dump_json(), encoding="utf-8")
    assert main(["mesh-check", str(path)]) == 0
    result = MeshBuildResult.model_validate_json(capsys.readouterr().out)
    assert result.mesh.generation.version == "structured-rectangle/1"
    path.write_text(request(generator_version="unknown").model_dump_json(), encoding="utf-8")
    assert main(["mesh-check", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["mesh"] is None


@pytest.mark.parametrize("topology", ["plane3", "plane4"])
def test_generated_body_force_refinement_converges_to_independent_quadratic_solution(topology):
    value = benchmark_model()
    value["materials"][0]["nu"] = 0
    value["gravity"] = [2, 0, 0]
    value["load_patterns"][0]["self_weight_multiplier"] = 1
    value["loads"] = [dict(value["loads"][0], id="balance", edge=3, value=[-2000, 0, 0])]
    errors = []
    for n in (2, 4, 8):
        target = (math.sqrt(2) if topology == "plane3" else 1) / n
        mesh = build_mesh(request(value, topology, target)).mesh
        assert mesh is not None
        raw = solve(mesh)
        ux = {
            d.node_id: raw.cases[0].displacements[d.index]
            for d in raw.dof_map.entries
            if d.dof == "UX"
        }
        bottom = sorted(
            (node.coordinates[0], ux[node.id])
            for node in mesh.generation.generated_model.nodes
            if node.coordinates[1] == 0
        )
        error = (
            sum(
                (
                    0.5 * (a[1] + b[1])
                    - 2000 / 200e9 * (0.5 * (a[0] + b[0]) - 0.5 * (0.5 * (a[0] + b[0])) ** 2)
                )
                ** 2
                * (b[0] - a[0])
                for a, b in zip(bottom, bottom[1:], strict=False)
            )
            ** 0.5
        )
        errors.append(error)
    assert errors[1] < 0.75 * errors[0] and errors[2] < 0.75 * errors[1]
