"""Explicit revision-owned Pa edge loads; old model bytes and hashes stay compatible."""

import copy
import json
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.application.model_commands.commands import changes, execute, protected_changes
from fea_backend.cli import main
from fea_backend.domain.compilation import CompiledLoad, CompileRequest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.plane import PlaneSolveRequest, PlaneSolveResult
from fea_backend.domain.proposals import MoveNode
from fea_backend.domain.serialization import canonical_bytes, content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.plane import solve_plane
from tests.numerical.plane2d.helpers import mesh

ROOT = Path(__file__).resolve().parents[3]


def frozen_request(**kwargs):
    value = mesh(**kwargs)
    value["model"]["loads"] = [
        dict(
            id=load["id"],
            kind="edge_traction",
            pattern_id=load["pattern_id"],
            target_id=load["element_id"],
            edge=load["edge"],
            coordinate_system="global",
            value=[*load["traction"], 0.0],
        )
        for load in value.pop("edge_tractions")
    ]
    return value


def compiled(value):
    request = PlaneSolveRequest.model_validate(value)
    return compile_model(
        request.model,
        CompileRequest(
            revision_id=request.revision_id,
            revision_hash=content_hash(request.model),
            settings=request.compiler,
        ),
    )


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_revision_owned_traction_runs_real_kernel_with_independent_tension(topology, mode):
    value = frozen_request(topology=topology, n=2, mode=mode)
    request = PlaneSolveRequest.model_validate(value)
    before = canonical_bytes(request.model)
    result = solve_plane(request)
    compilation = compiled(value)
    assert compilation.model is not None and compilation.report.compilation_ready
    assert not compilation.report.analysis_ready
    assert all(load.kind == "edge_traction" and load.edge == 1 for load in compilation.model.loads)
    assert result.revision_hash == content_hash(request.model)
    assert result.compiled_hash == compilation.model.compiled_hash
    assert canonical_bytes(request.model) == before
    force = sum(
        result.cases[0].applied_loads[d.index] for d in result.dof_map.entries if d.dof == "UX"
    )
    assert force == pytest.approx(120.0, rel=1e-13)
    for d, u in zip(result.dof_map.entries, result.cases[0].displacements, strict=True):
        if d.node_id == "n:2:2" and d.dof == "UX":
            assert u == pytest.approx(
                (0.91 if mode == "plane-strain" else 1.0) * 1200 / 200e9, rel=3e-11
            )
    for element in result.plane_elements:
        for point in element.points:
            np.testing.assert_allclose(point.stress, [1200, 0, 0], rtol=3e-11, atol=2e-10)
            assert point.sigma_zz == pytest.approx(
                360.0 if mode == "plane-strain" else 0.0, abs=1e-9
            )


@pytest.mark.parametrize("field", ["edge", "value", "target_id", "pattern_id"])
def test_revision_and_compiled_hash_bind_every_edge_traction_field(field):
    value = frozen_request(n=2)
    value["model"]["load_patterns"].append(
        dict(id="other-pattern", name="Other", self_weight_multiplier=0.0)
    )
    baseline = compiled(value).model
    assert baseline is not None
    altered = copy.deepcopy(value)
    altered["model"]["loads"][0][field] = {
        "edge": 2,
        "value": [2400.0, 0.0, 0.0],
        "target_id": "e:0:0:0",
        "pattern_id": "other-pattern",
    }[field]
    changed = compiled(altered).model
    assert changed is not None
    assert changed.revision_hash != baseline.revision_hash
    assert changed.compiled_hash != baseline.compiled_hash
    assert changed.canonical_snapshot != baseline.canonical_snapshot


@pytest.mark.parametrize(
    "problem,code,pointer",
    [
        ("missing-element", "REFERENCE_NOT_FOUND", "/loads/0/target_id"),
        ("node-target", "REFERENCE_NOT_FOUND", "/loads/0/target_id"),
        ("missing-pattern", "REFERENCE_NOT_FOUND", "/loads/0/pattern_id"),
        ("triangle-edge", "INVALID_EDGE_INDEX", "/loads/0/edge"),
        ("z-force", "OUT_OF_PLANE_LOAD", "/loads/0/value/2"),
        ("duplicate", "DUPLICATE_ID", "/loads/1/id"),
    ],
)
def test_bad_edge_reference_and_physics_have_precise_pointers(problem, code, pointer):
    value = frozen_request(topology="cst")
    load = value["model"]["loads"][0]
    if problem == "missing-element":
        load["target_id"] = "missing"
    elif problem == "node-target":
        load["target_id"] = "n:0:0"
    elif problem == "missing-pattern":
        load["pattern_id"] = "missing"
    elif problem == "triangle-edge":
        load["edge"] = 3
    elif problem == "z-force":
        load["value"][2] = 1.0
    else:
        value["model"]["loads"].append(copy.deepcopy(load))
    result = compiled(value)
    assert result.model is None
    assert any(i.code == code and i.pointer == pointer for i in result.report.issues)


@pytest.mark.parametrize(
    "field,value",
    [
        ("edge", -1),
        ("edge", 4),
        ("edge", True),
        ("edge", 1.0),
        ("coordinate_system", "local"),
        ("value", [float("inf"), 0.0, 0.0]),
        ("value", [1.0, 0.0]),
    ],
)
def test_traction_schema_rejects_ambiguous_indices_coordinates_and_nonfinite_values(field, value):
    request = frozen_request()
    request["model"]["loads"][0][field] = value
    with pytest.raises(ValidationError):
        PlaneSolveRequest.model_validate(request)


def test_compiled_edge_index_is_required_only_for_explicit_global_xy_traction():
    base = dict(
        source_id="l",
        pattern_id="p",
        target_analysis_id="e",
        kind="edge_traction",
        coordinate_system="global",
        values=[1.0, 0.0, 0.0],
        edge=1,
    )
    assert CompiledLoad.model_validate(base).edge == 1
    for updates in (
        dict(edge=None),
        dict(kind="nodal"),
        dict(coordinate_system="local"),
        dict(origin="self_weight"),
        dict(values=[1.0, 0.0, 1.0]),
        dict(nodal_values=[[0, 1.0]]),
    ):
        with pytest.raises(ValidationError):
            CompiledLoad.model_validate({**base, **updates})
    old = CompiledLoad.model_validate(
        {k: v for k, v in {**base, "kind": "body_force"}.items() if k != "edge"}
    )
    assert "edge" not in old.model_dump(mode="json")


@pytest.mark.parametrize(
    "name",
    [
        "cst-plane-stress",
        "cst-plane-strain",
        "cst-body-force",
        "q4-plane-stress",
        "q4-plane-strain",
        "q4-body-force",
    ],
)
def test_previous_m20_requests_keep_revision_compiled_hashes_and_numerical_values(name):
    request = PlaneSolveRequest.model_validate_json(
        (ROOT / f"examples/plane/{name}.request.json").read_text("utf-8")
    )
    historical = PlaneSolveResult.model_validate_json(
        (ROOT / f"examples/plane/{name}.result.json").read_text("utf-8")
    )
    result = solve_plane(request)
    assert result.revision_hash == historical.revision_hash
    assert result.compiled_hash == historical.compiled_hash
    assert result.request_hash == historical.request_hash
    assert result.implementation_hash != historical.implementation_hash
    np.testing.assert_allclose(
        result.cases[0].displacements, historical.cases[0].displacements, rtol=2e-12, atol=1e-22
    )
    np.testing.assert_allclose(
        result.cases[0].applied_loads, historical.cases[0].applied_loads, rtol=1e-14
    )


def test_legacy_extra_and_canonical_traction_have_explicit_additive_or_duplicate_semantics():
    value = frozen_request()
    extra = mesh()["edge_tractions"][0]
    value["edge_tractions"] = [extra]
    with pytest.raises(BackendError) as error:
        solve_plane(PlaneSolveRequest.model_validate(value))
    assert error.value.code == "INPUT_INVALID" and error.value.pointer == "/edge_tractions/0"
    extra["id"] = "additional-traction"
    result = solve_plane(PlaneSolveRequest.model_validate(value))
    force = sum(
        result.cases[0].applied_loads[d.index] for d in result.dof_map.entries if d.dof == "UX"
    )
    assert force == pytest.approx(240.0, rel=1e-13)


def test_moving_loaded_plane_geometry_preserves_traction_and_protects_load_domain():
    before = PlaneSolveRequest.model_validate(frozen_request(n=2)).model
    command = MoveNode(
        op="MoveNode",
        node_id="n:2:2",
        expected_coordinates=(1.0, 1.0, 0.0),
        coordinates=(1.1, 1.0, 0.0),
    )
    after = execute(before, (command,))
    assert after.loads == before.loads
    assert protected_changes(before, changes(before, after)) == ("loads",)


def test_formal_canonical_json_is_usable_by_both_offline_clis(tmp_path, capsys):
    value = frozen_request()
    value["model"] = CanonicalModel.model_validate(value["model"]).model_dump(mode="json")
    source = tmp_path / "canonical.json"
    source.write_text(json.dumps(value["model"]), encoding="utf-8")
    assert main(["compile-model", str(source), "--revision-id", value["revision_id"]]) == 0
    compiled_json = json.loads(capsys.readouterr().out)
    assert compiled_json["model"]["loads"][0]["edge"] == 1
    request = tmp_path / "request.json"
    request.write_text(json.dumps(value), encoding="utf-8")
    assert main(["plane-solve", str(request)]) == 0
    result = PlaneSolveResult.model_validate_json(capsys.readouterr().out)
    assert result.compiled_hash == compiled_json["model"]["compiled_hash"]
    assert result.revision_hash == content_hash(CanonicalModel.model_validate(value["model"]))
