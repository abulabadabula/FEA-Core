"""CST/general-Q4 frozen adapter, independent quality, identity and Worker tests."""

import json
import subprocess
import sys
from uuid import uuid4

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.domain.contracts import RawResult, ResultField
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import normalize
from fea_backend.solvers.native.shell.adapter import ENGINE, NativeShellAdapter
from fea_backend.solvers.native.shell.verification import (
    PLANAR_POLICY,
    planar_benchmark,
    surface_outputs,
)
from fea_backend.solvers.registry import production_registry
from tests.numerical.postprocessing.helpers import planned

KINDS = ("triangle-membrane", "quad-membrane", "quad-shell")
CONFIGS = [
    ("triangle-membrane", False),
    ("triangle-membrane", True),
    ("quad-membrane", False),
    ("quad-shell", False),
    ("quad-shell", True),
]


@pytest.fixture(scope="module")
def registry():
    r = production_registry((ENGINE,))
    assert len(r.available()) == 1, r.excluded
    return r


def run(registry, kind, value=None, settings=PLANAR_POLICY):
    return planned(
        registry,
        value or planar_benchmark(kind),
        engine=ENGINE,
        compile_settings=settings,
        outputs=surface_outputs("Shell-Thick" if kind == "quad-shell" else "Membrane"),
    )


@pytest.mark.parametrize("kind,mixed", CONFIGS)
@pytest.mark.parametrize("mode", ["pure", "traction", "selfweight", "settlement", "signed"])
def test_planar_actual_adapter_independent_quality_and_fields(registry, kind, mixed, mode):
    value = planar_benchmark(kind, mixed=mixed)
    settings = PLANAR_POLICY
    if mode in {"traction", "selfweight"}:
        value["loads"] = []
        if mode == "traction":
            for e in value["elements"]:
                if e["kind"] == "surface":
                    value["loads"].append(
                        dict(
                            id="q" + e["id"],
                            kind="surface_traction",
                            pattern_id="pattern",
                            target_id=e["id"],
                            coordinate_system="global",
                            value=[0, 0, -2] if kind == "quad-shell" else [2, 3, 0],
                        )
                    )
        else:
            value["gravity"] = [0, 0, -10] if kind == "quad-shell" else [10, 0, 0]
            value["load_patterns"][0]["self_weight_multiplier"] = 1
    if mode == "settlement":
        settings = PLANAR_POLICY.model_validate(
            {
                **PLANAR_POLICY.model_dump(mode="json"),
                "prescribed_displacements": [
                    dict(node_id=n, dof="UZ" if kind == "quad-shell" else "UX", value=0.002)
                    for n in ("n0", "n3")
                ],
            }
        )
    if mode == "signed":
        value["load_cases"].append(
            dict(id="double", kind="linear_static", patterns=[dict(pattern_id="pattern", factor=2)])
        )
        value["load_combinations"] = [
            dict(
                id="signed",
                kind="linear_add",
                cases=[dict(case_id="case", factor=-1), dict(case_id="double", factor=2)],
            )
        ]
    raw, manifest, model, plan = run(registry, kind, value, settings)
    assert RawResult.model_validate_json(raw.model_dump_json()) == raw
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", [
        (m.name, m.error, m.failure_limit)
        for m in bundle.normalization.quality.metrics
        if m.status != "passed"
    ]
    stress = [r for r in bundle.fields if r.field == "shell_surface_stress"]
    expected_form = {
        "triangle-membrane": "cst_membrane",
        "quad-membrane": "q4_membrane",
        "quad-shell": "mindlin_mitc4",
    }[kind]
    assert {r.formulation for r in stress} == {expected_form}
    assert len(stress) == (4 if kind == "triangle-membrane" else 8) * len(plan.request.case_ids)
    assert {r.topology for r in stress} == (
        {"shell3"} if kind == "triangle-membrane" else {"shell4"}
    )
    assert sum(
        p.integration_measure for m in raw.shell_data.shells for p in m.cases[0].points
    ) == pytest.approx(1 if kind == "triangle-membrane" else 1.15)
    if kind != "quad-shell":
        assert not any(
            r.field in {"shell_bending_moment", "shell_shear_force"} for r in bundle.fields
        )
    if mode in {"pure", "settlement", "signed"}:
        row = next(
            r
            for r in bundle.fields
            if r.field == "nodal_translation"
            and r.entity_id == "n1"
            and r.case_id == ("signed" if mode == "signed" else "case")
        )
        expected = -0.0005 if kind == "quad-shell" else 1 / (1e6 + (2e5 if mixed else 0))
        expected = (
            expected * 3 if mode == "signed" else expected + (0.002 if mode == "settlement" else 0)
        )
        assert row.components[2 if kind == "quad-shell" else 0] == pytest.approx(
            expected, rel=2e-10, abs=1e-12
        )


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("mode", ["reverse", "cycle", "rotation"])
def test_general_surface_normals_and_cartesian_rotation(registry, kind, mode):
    value = planar_benchmark(kind)
    first = run(registry, kind, value)
    result0 = normalize(first[0], first[1], model=first[2], plan=first[3])
    R = np.eye(3)
    if mode == "rotation":
        phi = 0.31
        R = np.array([[np.cos(phi), -np.sin(phi), 0], [0, 0, 1], [-np.sin(phi), -np.cos(phi), 0]])
        for node in value["nodes"]:
            node["coordinates"] = (R @ np.array(node["coordinates"])).tolist()
        for load in value["loads"]:
            load["force"] = (R @ np.array(load["force"])).tolist()
            load["moment"] = (R @ np.array(load["moment"])).tolist()
    else:
        for e in value["elements"]:
            n = e["node_ids"]
            e["node_ids"] = [n[0], *n[:0:-1]] if mode == "reverse" else [*n[1:], n[0]]
    second = run(registry, kind, value)
    result = normalize(second[0], second[1], model=second[2], plan=second[3])
    assert result.quality == "passed"
    for old in (r for r in result0.fields if r.field == "nodal_translation"):
        row = next(
            r
            for r in result.fields
            if r.field == "nodal_translation" and r.entity_id == old.entity_id
        )
        a = np.array([v or 0 for v in old.components])
        b = np.array([v or 0 for v in row.components])
        np.testing.assert_allclose(b, R @ a, atol=1e-12)

    def tensor(row):
        s = row.components
        mat = np.array([[s[0], s[2], 0], [s[2], s[1], 0], [0, 0, 0]])
        axes = np.array(row.local_axes)
        return axes.T @ mat @ axes

    for row in (r for r in result.fields if r.field == "shell_surface_stress"):
        physical_side = (
            ("bottom" if row.surface_side == "top" else "top")
            if mode == "reverse"
            else row.surface_side
        )
        candidates = [
            r
            for r in result0.fields
            if r.field == row.field
            and r.entity_id == row.entity_id
            and r.surface_side == physical_side
        ]
        old = min(
            candidates, key=lambda p: np.linalg.norm(R @ np.array(p.coordinates) - row.coordinates)
        )
        np.testing.assert_allclose(tensor(row), R @ tensor(old) @ R.T, atol=1e-7)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    "target",
    ["matrix", "load", "strain", "shear", "stress", "action", "weight", "coordinate", "topology"],
)
def test_general_surface_independent_quality_rejects_corruption(registry, kind, target):
    raw, manifest, model, plan = run(registry, kind)
    value = raw.model_dump(mode="json")
    data = value["shell_data"]
    case = data["shells"][0]["cases"][0]
    if target == "matrix":
        data["stiffness"]["data"][0] += 1e5
    elif target == "load":
        data["cases"][0]["applied_loads"][0] += 10
    elif target == "action":
        case["end_actions"][0] += 10
    elif target == "topology":
        data["shells"][0]["node_ids"] = data["shells"][0]["node_ids"][:-1]
    else:
        field = {
            "strain": "membrane_strain",
            "shear": "shear_force",
            "stress": "top_stress",
            "coordinate": "coordinates",
            "weight": "integration_measure",
        }[target]
        if field == "integration_measure":
            case["points"][0][field] *= 2
        else:
            case["points"][0][field][0] += 100
    if target in {"weight", "coordinate", "topology"}:
        with pytest.raises((BackendError, ValidationError)):
            normalize(RawResult.model_validate(value), manifest, model=model, plan=plan)
    else:
        assert (
            normalize(RawResult.model_validate(value), manifest, model=model, plan=plan).quality
            == "failed"
        )


@pytest.mark.parametrize("kind,mixed", CONFIGS)
@pytest.mark.windows_process
def test_planar_shapes_actual_isolated_worker(registry, tmp_path, kind, mixed):
    from fea_backend.workers.runner.numerical import execute

    value = planar_benchmark(kind, mixed=mixed)
    _, _, _, plan = run(registry, kind, value)
    header, measurement = execute(
        SolveContext(
            model=CanonicalModel.model_validate(value),
            plan=plan,
            attempt_id=uuid4(),
            result_id=uuid4(),
            limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=512),
        ),
        tmp_path / "planar",
    )
    assert header.quality == "passed" and measurement.exit_code == 0
    from fea_backend.application.result_queries.codec import read_file_rows

    rows = list(
        read_file_rows(
            tmp_path / "planar/output/fields.bin", header.fields_index, header.field_rows
        )
    )
    assert {r.topology for r in rows if r.field == "shell_surface_stress"} == (
        {"shell3"} if kind == "triangle-membrane" else {"shell4"}
    )


@pytest.mark.parametrize("kind", KINDS)
def test_general_surface_cli(kind, tmp_path):
    source = tmp_path / "model.json"
    source.write_text(
        CanonicalModel.model_validate(planar_benchmark(kind)).model_dump_json(), encoding="utf-8"
    )
    request = tmp_path / "request.json"
    request.write_text(
        json.dumps(
            dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=["case"],
                    output_fields=surface_outputs(
                        "Shell-Thick" if kind == "quad-shell" else "Membrane"
                    ),
                    wall_time_seconds=60,
                    memory_mib=512,
                ),
                solver=dict(mode="auto", allowed_engines=[ENGINE]),
                settings=dict(compiler=PLANAR_POLICY.model_dump(mode="json"), postprocessing={}),
            )
        ),
        encoding="utf-8",
    )
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "fea_backend.cli",
            "solve-model",
            str(source),
            "--engine",
            ENGINE,
            "--request",
            str(request),
            "--revision-id",
            str(uuid4()),
            "--normalize",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    assert json.loads(process.stdout)["quality"] == "passed"


def test_cst_raw_and_public_topology_are_strict(registry):
    raw, manifest, model, plan = run(registry, "triangle-membrane")
    result = normalize(raw, manifest, model=model, plan=plan)
    row = next(r for r in result.fields if r.field == "shell_surface_stress")
    assert row.topology == "shell3" and row.point_index == 0
    for updates in (
        {"topology": "shell4"},
        {"formulation": "q4_membrane"},
        {"point_index": 1},
        {"formulation": "mindlin_mitc4"},
    ):
        with pytest.raises(ValidationError):
            ResultField.model_validate({**row.model_dump(), **updates})
    with pytest.raises(ValidationError):
        value = raw.model_dump(mode="json")
        value["shell_data"]["shells"][0]["cases"][0]["local_displacements"].append(0.0)
        RawResult.model_validate(value)


def test_general_pressure_uses_mapped_shape_integrals(registry):
    value = planar_benchmark("quad-shell")
    value["loads"] = [
        dict(id="p", kind="normal_pressure", pattern_id="pattern", target_id="shell", pressure=1.0)
    ]
    raw, manifest, model, plan = run(registry, "quad-shell", value)
    assert normalize(raw, manifest, model=model, plan=plan).quality == "passed"
    for node, expected in zip(("n0", "n1", "n2", "n3"), (-0.275, -0.3, -0.3, -0.275), strict=True):
        index = next(e.index for e in model.dof_map.entries if e.node_id == node and e.dof == "UZ")
        assert raw.shell_data.cases[0].applied_loads[index] == pytest.approx(expected, abs=1e-14)


def test_general_surface_hanging_vertex_is_not_silently_tied(registry):
    from fea_backend.solvers.native.shell.verification import compiled

    value = planar_benchmark("quad-shell", mixed=True)
    value["nodes"].append(dict(id="hanging", coordinates=[0.5, 0, 0]))
    value["elements"][1]["node_ids"] = ["n0", "hanging"]
    model = compiled(value, PLANAR_POLICY)
    issues = NativeShellAdapter().validate(model, ())
    assert issues and issues[0].code == "SHELL_CONNECTION_UNSUPPORTED"


@pytest.mark.parametrize("mode", ["pressure", "selfweight"])
def test_general_normal_pressure_reverses_and_global_weight_does_not(registry, mode):
    value = planar_benchmark("quad-shell")
    value["loads"] = []
    if mode == "pressure":
        value["loads"] = [
            dict(
                id="p",
                kind="normal_pressure",
                pattern_id="pattern",
                target_id="shell",
                pressure=1.0,
            )
        ]
    else:
        value["gravity"] = [0, 0, -10]
        value["load_patterns"][0]["self_weight_multiplier"] = 1
    first = run(registry, "quad-shell", value)
    value["elements"][0]["node_ids"] = ["n0", "n3", "n2", "n1"]
    second = run(registry, "quad-shell", value)
    assert normalize(second[0], second[1], model=second[2], plan=second[3]).quality == "passed"
    sign = -1 if mode == "pressure" else 1
    np.testing.assert_allclose(
        second[0].shell_data.cases[0].displacements,
        sign * np.array(first[0].shell_data.cases[0].displacements),
        atol=1e-12,
    )
    np.testing.assert_allclose(
        second[0].shell_data.cases[0].applied_loads,
        sign * np.array(first[0].shell_data.cases[0].applied_loads),
        atol=1e-12,
    )


def test_mixed_cst_q4_membrane_preserves_both_topologies_in_quality(registry):
    from tests.numerical.shells.test_surface_behaviors import surface_grid

    value = surface_grid("Membrane", 3, 1, nu=0.0)
    cells = []
    for i, e in enumerate(value["elements"]):
        a, b, c, d = e["node_ids"]
        cells += (
            [e]
            if i == 1
            else [
                {**e, "id": e["id"] + "a", "node_ids": [a, b, c]},
                {**e, "id": e["id"] + "b", "node_ids": [a, c, d]},
            ]
        )
    value["elements"] = cells
    value["loads"] = [
        dict(
            id=f"f{j}",
            kind="nodal",
            pattern_id="pattern",
            target_id=f"n:3:{j}",
            force=[0.5, 0, 0],
            moment=[0, 0, 0],
        )
        for j in (0, 1)
    ]
    raw, manifest, model, plan = run(registry, "quad-membrane", value)
    result = normalize(raw, manifest, model=model, plan=plan)
    assert result.quality == "passed"
    rows = [r for r in result.fields if r.field == "shell_surface_stress"]
    assert {r.topology for r in rows} == {"shell3", "shell4"}
    assert len(rows) == 16
    assert {r.formulation for r in rows} == {"cst_membrane", "q4_membrane"}
