"""Independent raw checks, adversarial coherent data corruption and portable CLI."""

import json
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.cli import main
from fea_backend.domain.plane import (
    PlaneCheckResult,
    PlaneCheckSettings,
    PlaneSolveRequest,
    PlaneSolveResult,
)
from fea_backend.errors import BackendError
from fea_backend.postprocessing.plane import check_plane
from fea_backend.solvers.native.plane import solve_plane
from tests.numerical.plane2d.test_frozen_loads import frozen_request

ROOT = Path(__file__).resolve().parents[3]


def run(**kwargs):
    request = PlaneSolveRequest.model_validate(frozen_request(**kwargs))
    return request, solve_plane(request)


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_portable_json_has_real_csr_and_independent_tension_checks(topology, mode):
    request, raw = run(topology=topology, n=2, mode=mode)
    assert raw.system is not None
    assert raw.system.stiffness.size == 18 and raw.system.stiffness.format == "csr"
    assert all(node.coordinates[2] == 0 for node in raw.system.nodes)
    restored = PlaneSolveResult.model_validate_json(raw.model_dump_json())
    assert restored == raw
    report = check_plane(request, restored)
    assert report.quality.status == "passed"
    assert len(report.quality.metrics) >= 15
    assert not report.publication_ready and not report.quality.design_code_checked
    assert report.request_hash == raw.request_hash
    assert PlaneCheckResult.model_validate_json(report.model_dump_json()) == report
    # Closed-form expectation, independent of both element implementations.
    for element in raw.plane_elements:
        for point in element.points:
            np.testing.assert_allclose(point.stress, [1200.0, 0.0, 0.0], rtol=3e-11, atol=2e-10)
            assert point.sigma_zz == pytest.approx(
                360.0 if mode == "plane-strain" else 0.0, abs=1e-9
            )


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("body", ["explicit", "selfweight"])
def test_body_density_and_analytic_polygon_resultants(topology, body):
    value = frozen_request(topology=topology, n=3, nu=0.0)
    value["model"]["loads"] = []
    if body == "selfweight":
        value["model"]["gravity"] = [2.0, 0.0, 0.0]
        value["model"]["load_patterns"][0]["self_weight_multiplier"] = 1.0
    else:
        value["model"]["loads"] = [
            dict(
                id=f"body:{i}",
                kind="body_force",
                pattern_id="p",
                target_id=e["id"],
                coordinate_system="global",
                value=[2000.0, 0.0, 0.0],
            )
            for i, e in enumerate(value["model"]["elements"])
        ]
    request = PlaneSolveRequest.model_validate(value)
    raw = solve_plane(request)
    checked = check_plane(request, raw)
    assert checked.quality.status == "passed"
    assert sum(
        raw.cases[0].applied_loads[d.index] for d in raw.dof_map.entries if d.dof == "UX"
    ) == pytest.approx(200.0, rel=1e-13)


@pytest.mark.parametrize("topology", ["cst", "q4"])
def test_distorted_shear_patch_with_prescribed_boundary_and_free_interior(topology):
    value = frozen_request(topology=topology, n=2)
    value["model"]["loads"] = []
    value["model"]["supports"] = []
    prescribed = []
    for node in value["model"]["nodes"]:
        x, y, _ = node["coordinates"]
        if x == y == 0.5:
            node["coordinates"] = [0.39, 0.57, 0.0]
        else:
            value["model"]["supports"].append(dict(node_id=node["id"], fixed_dofs=["UX", "UY"]))
            prescribed.extend(
                [
                    dict(node_id=node["id"], dof="UX", value=0.001 * y),
                    dict(node_id=node["id"], dof="UY", value=0.001 * x),
                ]
            )
    value["compiler"] = dict(prescribed_displacements=prescribed)
    request = PlaneSolveRequest.model_validate(value)
    raw = solve_plane(request)
    assert check_plane(request, raw).quality.status == "passed"
    for cell in raw.plane_elements:
        for point in cell.points:
            assert point.stress[2] == pytest.approx(200e9 / 2.6 * 0.002, rel=2e-12)


@pytest.mark.parametrize(
    "field",
    [
        "stiffness",
        "rhs",
        "u",
        "r",
        "strain",
        "stress",
        "sigma_zz",
        "epsilon_zz",
        "coordinates",
        "natural",
        "measure",
        "energy",
    ],
)
def test_independent_check_rejects_each_numeric_corruption(field):
    request, raw = run(mode="plane-strain")
    data = raw.model_dump(mode="json")
    point = data["plane_elements"][0]["points"][0]
    case = data["cases"][0]
    if field == "stiffness":
        data["system"]["stiffness"]["data"][0] *= 2
    elif field == "rhs":
        case["applied_loads"][-1] += 1.0
    elif field == "u":
        case["displacements"][-1] += 1e-5
    elif field == "r":
        case["reactions"][0] += 1.0
    elif field == "strain":
        point["strain"][0] += 1e-5
    elif field == "stress":
        point["stress"][0] += 1.0
    elif field == "sigma_zz":
        point["sigma_zz"] += 1.0
    elif field == "epsilon_zz":
        point["epsilon_zz"] += 1e-5
    elif field == "coordinates":
        point["coordinates"][0] += 0.01
    elif field == "natural":
        point["natural_coordinates"][0] += 0.01
    elif field == "measure":
        point["integration_measure"] *= 2
    else:
        case["measurements"]["discrete_strain_energy"] += 1.0
    checked = check_plane(request, PlaneSolveResult.model_validate(data))
    assert checked.quality.status == "failed"
    assert any(m.status == "failed" for m in checked.quality.metrics)


def test_coherent_forged_k_loads_reactions_and_stress_cannot_self_certify():
    request, raw = run()
    data = raw.model_dump(mode="json")
    data["system"]["stiffness"]["data"] = [2 * v for v in data["system"]["stiffness"]["data"]]
    for case in data["cases"]:
        for name in ("applied_loads", "reactions"):
            case[name] = [2 * v for v in case[name]]
        case["measurements"]["discrete_strain_energy"] *= 2
    for cell in data["plane_elements"]:
        for point in cell["points"]:
            point["stress"] = [2 * v for v in point["stress"]]
    report = check_plane(request, PlaneSolveResult.model_validate(data)).quality
    failed = {m.name for m in report.metrics if m.status == "failed"}
    assert {
        "plane_stiffness",
        "plane_consistent_rhs",
        "plane_reactions",
        "plane_point_stress",
    } <= failed


@pytest.mark.parametrize(
    "field", ["request_hash", "revision_hash", "compiled_hash", "nodes", "dof_map"]
)
def test_binding_tampering_has_stable_error(field):
    request, raw = run()
    data = raw.model_dump(mode="json")
    if field.endswith("hash"):
        data[field] = "sha256:" + "0" * 64
    elif field == "nodes":
        data["system"]["nodes"][0]["coordinates"][0] += 0.01
    else:
        data["dof_map"]["free_indices"] = []
    with pytest.raises(BackendError) as error:
        check_plane(request, PlaneSolveResult.model_validate(data))
    assert error.value.code == "RESULT_BINDING_INVALID"


@pytest.mark.parametrize("field", ["missing_cell", "unknown_cell", "duplicate_cell", "formulation"])
def test_missing_or_unknown_point_mapping_is_not_silently_skipped(field):
    request, raw = run()
    data = raw.model_dump(mode="json")
    if field == "missing_cell":
        data["plane_elements"] = []
    elif field == "unknown_cell":
        data["plane_elements"][0]["entity_id"] = "unknown"
    elif field == "duplicate_cell":
        data["plane_elements"] *= 2
    else:
        data["plane_elements"][0]["formulation"] = "plane-strain"
    with pytest.raises((ValidationError, BackendError)):
        check_plane(request, PlaneSolveResult.model_validate(data))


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
def test_legacy_request_remains_checkable_but_old_result_needs_portable_data(name):
    request = PlaneSolveRequest.model_validate_json(
        (ROOT / f"examples/plane/{name}.request.json").read_text("utf-8")
    )
    old = PlaneSolveResult.model_validate_json(
        (ROOT / f"examples/plane/{name}.result.json").read_text("utf-8")
    )
    assert old.system is None
    with pytest.raises(BackendError) as error:
        check_plane(request, old)
    assert error.value.code == "PLANE_SYSTEM_REQUIRED"
    assert check_plane(request, solve_plane(request)).quality.status == "passed"


def test_checking_does_not_call_engine_or_use_reported_success(monkeypatch):
    request, raw = run()
    from fea_backend.solvers.native import kernel, plane_elements

    def prohibited(*args, **kwargs):
        raise AssertionError("Checker must not call the engine")

    monkeypatch.setattr(kernel, "solve", prohibited)
    monkeypatch.setattr(plane_elements, "build_plane", prohibited)
    assert check_plane(request, raw).quality.status == "passed"


def test_case_dag_duplicate_pattern_terms_and_negative_rhs_are_checked():
    value = frozen_request()
    value["model"]["load_cases"][0]["patterns"].append(dict(pattern_id="p", factor=0.5))
    value["model"]["load_cases"].append(
        dict(id="c2", kind="linear_static", patterns=[dict(pattern_id="p", factor=-2.0)])
    )
    value["model"]["load_combinations"] = [
        dict(
            id="combo",
            kind="linear_add",
            cases=[dict(case_id="c", factor=1.0), dict(case_id="c2", factor=0.25)],
        )
    ]
    value["case_ids"] = ["c", "c2", "combo"]
    request = PlaneSolveRequest.model_validate(value)
    raw = solve_plane(request)
    assert check_plane(request, raw).quality.status == "passed"
    forces = [
        sum(c.applied_loads[d.index] for d in raw.dof_map.entries if d.dof == "UX")
        for c in raw.cases
    ]
    assert forces == pytest.approx([180.0, -240.0, 120.0], rel=1e-13)


def test_mixed_result_is_portable_but_not_partially_certified():
    value = frozen_request()
    value["model"]["nodes"].append(dict(id="tip", coordinates=[2.0, 1.0, 0.0]))
    value["model"]["sections"].append(
        dict(id="beam-section", kind="frame2d", material_id="m", A=0.01, Iz=1e-5)
    )
    value["model"]["elements"].append(
        dict(id="beam", kind="frame2d", node_ids=["n:1:1", "tip"], section_id="beam-section")
    )
    value["model"]["supports"].append(dict(node_id="n:1:1", fixed_dofs=["RZ"]))
    request = PlaneSolveRequest.model_validate(value)
    raw = solve_plane(request)
    assert raw.system is not None
    with pytest.raises(BackendError) as error:
        check_plane(request, raw)
    assert error.value.code == "UNSUPPORTED_FEATURE"


@pytest.mark.parametrize("field,value", [("stress_absolute", 1.0), ("strain_absolute", 0.1)])
def test_check_settings_cannot_disable_error_detection(field, value):
    with pytest.raises(ValidationError):
        PlaneCheckSettings.model_validate({field: value})


def test_real_cli_returns_failed_report_and_nonzero_exit_for_tampering(tmp_path, capsys):
    request, raw = run()
    request_path = tmp_path / "request.json"
    raw_path = tmp_path / "raw.json"
    request_path.write_text(request.model_dump_json(), encoding="utf-8")
    raw_path.write_text(raw.model_dump_json(), encoding="utf-8")
    args = ["plane-check", str(request_path), "--result", str(raw_path)]
    assert main(args) == 0
    checked = PlaneCheckResult.model_validate_json(capsys.readouterr().out)
    assert checked.quality.status == "passed"
    data = json.loads(raw.model_dump_json())
    data["plane_elements"][0]["points"][0]["sigma_zz"] = 99.0
    raw_path.write_text(json.dumps(data), encoding="utf-8")
    assert main(args) == 2
    failed = PlaneCheckResult.model_validate_json(capsys.readouterr().out)
    assert failed.quality.status == "failed"
    assert failed.result_checksum != checked.result_checksum
    raw_path.write_text('{"bad":true}', encoding="utf-8")
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "INPUT_SCHEMA_INVALID"


def test_nonfinite_model_copy_bypass_is_revalidated_by_checker():
    request, raw = run()
    case = raw.cases[0].model_copy(
        update={"displacements": tuple([float("nan")] * len(raw.dof_map.entries))}
    )
    forged = raw.model_copy(update={"cases": (case,)})
    with pytest.raises(BackendError) as error:
        check_plane(request, forged)
    assert error.value.code == "RESULT_INPUT_INVALID"
