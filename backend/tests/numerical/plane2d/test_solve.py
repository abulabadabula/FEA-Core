import json
import subprocess
import sys

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.cli import main
from fea_backend.domain.plane import PlaneSolveRequest, PlaneSolveResult
from fea_backend.errors import BackendError
from fea_backend.solvers.native.plane import solve_plane
from tests.numerical.plane2d.helpers import mesh


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_independent_uniform_shear_boundary_tractions(topology, mode):
    value = mesh(topology=topology, n=2, mode=mode)
    model = value["model"]
    model["supports"] = [
        dict(node_id="n:0:0", fixed_dofs=["UX", "UY"]),
        dict(node_id="n:2:0", fixed_dofs=["UY"]),
    ]
    value["edge_tractions"] = []
    nodes = {node["id"]: node["coordinates"] for node in model["nodes"]}
    for element in model["elements"]:
        ids = element["node_ids"]
        for edge, a in enumerate(ids):
            b = ids[(edge + 1) % len(ids)]
            x, y, _ = nodes[a]
            xx, yy, _ = nodes[b]
            traction = None
            if x == xx == 0:
                traction = [0.0, -1500.0]
            elif x == xx == 1:
                traction = [0.0, 1500.0]
            elif y == yy == 0:
                traction = [-1500.0, 0.0]
            elif y == yy == 1:
                traction = [1500.0, 0.0]
            if traction:
                value["edge_tractions"].append(
                    dict(
                        id=f"t:{len(value['edge_tractions'])}",
                        element_id=element["id"],
                        edge=edge,
                        pattern_id="p",
                        traction=traction,
                    )
                )
    result = solve_plane(PlaneSolveRequest.model_validate(value))
    gamma = 1500.0 / (200e9 / 2.6)
    for entry, u in zip(result.dof_map.entries, result.cases[0].displacements, strict=True):
        y = nodes[entry.node_id][1]
        assert u == pytest.approx(gamma * y if entry.dof == "UX" else 0.0, rel=3e-11, abs=1e-20)
    for element in result.plane_elements:
        for ip in element.points:
            np.testing.assert_allclose(ip.stress, [0, 0, 1500.0], rtol=3e-11, atol=2e-10)


@pytest.mark.parametrize("topology", ["cst", "q4"])
def test_explicit_body_force_equals_density_times_gravity_and_modulus_scaling(topology):
    value = mesh(topology=topology, n=2, nu=0.0)
    value["edge_tractions"] = []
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
    explicit = solve_plane(PlaneSolveRequest.model_validate(value))
    value["model"]["loads"] = []
    value["model"]["gravity"] = [2.0, 0.0, 0.0]
    value["model"]["load_patterns"][0]["self_weight_multiplier"] = 1.0
    weighted = solve_plane(PlaneSolveRequest.model_validate(value))
    np.testing.assert_allclose(
        explicit.cases[0].applied_loads, weighted.cases[0].applied_loads, rtol=1e-14
    )
    np.testing.assert_allclose(
        explicit.cases[0].displacements, weighted.cases[0].displacements, rtol=1e-14, atol=1e-22
    )
    value["model"]["materials"][0]["E"] *= 3
    value["model"]["sections"][0]["thickness"] *= 2
    scaled = solve_plane(PlaneSolveRequest.model_validate(value))
    np.testing.assert_allclose(
        np.array(explicit.cases[0].displacements) / 3,
        scaled.cases[0].displacements,
        rtol=2e-12,
        atol=1e-22,
    )
    np.testing.assert_allclose(
        np.array(explicit.cases[0].applied_loads) * 2, scaled.cases[0].applied_loads, rtol=1e-14
    )


def test_plane_production_capability_is_still_rejected():
    from fea_backend.domain.compilation import CompileRequest
    from fea_backend.domain.serialization import content_hash
    from fea_backend.preprocessing.compiler import compile_model
    from fea_backend.solvers.native.adapter import NativeAdapter

    request = PlaneSolveRequest.model_validate(mesh())
    compiled = compile_model(
        request.model,
        CompileRequest(revision_id=request.revision_id, revision_hash=content_hash(request.model)),
    )
    assert compiled.model is not None
    adapter = NativeAdapter()
    assert any(issue.severity == "error" for issue in adapter.validate(compiled.model, ()))
    assert all("plane" not in rule.formulation for rule in adapter.capabilities().verified_rules)


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_uniform_tension_traction_stress_zz_and_quality(topology, mode):
    value = mesh(topology=topology, n=2, mode=mode)
    result = solve_plane(PlaneSolveRequest.model_validate(value))
    E, nu, sigma = 200e9, 0.3, 1200.0
    for entry, u in zip(result.dof_map.entries, result.cases[0].displacements, strict=True):
        _, i, j = entry.node_id.split(":")
        x, y = int(i) / 2, int(j) / 2
        expected = sigma / E * x if entry.dof == "UX" else -nu * sigma / E * y
        if mode == "plane-strain":
            expected = (
                (1 - nu**2) * sigma / E * x if entry.dof == "UX" else -nu * (1 + nu) * sigma / E * y
            )
        assert u == pytest.approx(expected, rel=3e-11, abs=1e-20)
    assert len(result.dof_map.entries) == 18
    assert all(d.dof in {"UX", "UY"} for d in result.dof_map.entries)
    for element in result.plane_elements:
        assert not element.smoothed
        assert len(element.points) == (1 if topology == "cst" else 4)
        for ip in element.points:
            np.testing.assert_allclose(ip.stress, [sigma, 0, 0], rtol=3e-11, atol=2e-10)
            assert ip.sigma_zz == pytest.approx(
                nu * sigma if mode == "plane-strain" else 0, abs=1e-10
            )
            assert ip.epsilon_zz == pytest.approx(
                -nu * sigma / E if mode == "plane-stress" else 0, abs=1e-20
            )
    d = result.cases[0].measurements
    assert d.free_residual < 1e-12 and d.equilibrium_relative < 1e-12 and d.energy_relative < 1e-12
    assert result.factorizations == 1
    assert not result.quality_certified and not result.publication_ready
    assert PlaneSolveResult.model_validate_json(result.model_dump_json()) == result


@pytest.mark.parametrize("topology", ["cst", "q4"])
def test_affine_shear_patch_free_interior_and_distorted_mesh(topology):
    value = mesh(topology=topology, n=2)
    value["edge_tractions"] = []
    value["model"]["supports"] = []
    settlements = []
    for node in value["model"]["nodes"]:
        x, y, _ = node["coordinates"]
        if x == 0.5 and y == 0.5:
            node["coordinates"] = [0.39, 0.57, 0.0]
        else:
            value["model"]["supports"].append(dict(node_id=node["id"], fixed_dofs=["UX", "UY"]))
            settlements.extend(
                [
                    dict(node_id=node["id"], dof="UX", value=0.001 * y),
                    dict(node_id=node["id"], dof="UY", value=0.001 * x),
                ]
            )
    value["compiler"] = dict(prescribed_displacements=settlements)
    result = solve_plane(PlaneSolveRequest.model_validate(value))
    mu = 200e9 / (2 * 1.3)
    for element in result.plane_elements:
        for ip in element.points:
            np.testing.assert_allclose(ip.strain, [0, 0, 0.002], rtol=3e-12, atol=1e-17)
            np.testing.assert_allclose(ip.stress, [0, 0, mu * 0.002], rtol=3e-12, atol=3e-6)
    assert result.cases[0].measurements.prescribed_work > 0


@pytest.mark.parametrize("topology", ["cst", "q4"])
def test_body_force_self_weight_balance_and_nonaffine_mesh_convergence(topology):
    # Exact nu=0 solution on [0,1]^2: u_x=b/E*(x-x²/2), u_y=0.
    # Body b=1000*gravity(2) N/m³; left UX fixed, right traction free.
    # Independent stress is b*(1-x), exact strain energy=t*b²/(6E).
    errors = []
    displacement_errors = []
    for n in (2, 4, 8):
        value = mesh(topology=topology, n=n, nu=0.0)
        value["edge_tractions"] = []
        value["model"]["gravity"] = [2.0, 0.0, 0.0]
        value["model"]["load_patterns"][0]["self_weight_multiplier"] = 1.0
        request = PlaneSolveRequest.model_validate(value)
        result = solve_plane(request)
        forces = np.array(result.cases[0].applied_loads)
        rx = np.array(result.cases[0].reactions)
        ux = [d.index for d in result.dof_map.entries if d.dof == "UX"]
        assert forces[ux].sum() == pytest.approx(200.0, rel=1e-13)
        assert rx[ux].sum() == pytest.approx(-200.0, rel=2e-12)
        # Stress error integrated at raw points against closed form, never solver reference.
        error = sum(
            ip.integration_measure * (ip.stress[0] - 2000 * (1 - ip.coordinates[0])) ** 2
            for e in result.plane_elements
            for ip in e.points
        )
        # Centroid-only CST sampling underestimates exact L2 error. Add analytical variance
        # of the linear exact stress over each triangle, independent of the constant FE stress.
        if topology == "cst":
            error += 0.1 * 2000**2 / (18 * n * n)
        errors.append(error**0.5)
        nodal_ux = {
            d.node_id: result.cases[0].displacements[d.index]
            for d in result.dof_map.entries
            if d.dof == "UX"
        }
        # Independent boundary edge interpolation at x midpoints, away from FE nodes.
        displacement_errors.append(
            sum(
                (
                    0.5 * (nodal_ux[f"n:{i}:0"] + nodal_ux[f"n:{i + 1}:0"])
                    - 2000 / 200e9 * ((i + 0.5) / n - 0.5 * ((i + 0.5) / n) ** 2)
                )
                ** 2
                / n
                for i in range(n)
            )
            ** 0.5
        )
        energy = result.cases[0].measurements.discrete_strain_energy
        assert 0 < energy < 0.1 * 2000**2 / (6 * 200e9)
        assert result.cases[0].measurements.energy_relative < 1e-12
    assert errors[1] < 0.6 * errors[0] and errors[2] < 0.6 * errors[1]
    assert displacement_errors[1] < 0.6 * displacement_errors[0]
    assert displacement_errors[2] < 0.6 * displacement_errors[1]


def test_multi_rhs_combination_traction_scaling_and_request_hash():
    value = mesh(n=2)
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
    result = solve_plane(PlaneSolveRequest.model_validate(value))
    u = np.array([c.displacements for c in result.cases])
    np.testing.assert_allclose(u[1], -2 * u[0], rtol=1e-13, atol=1e-22)
    np.testing.assert_allclose(u[2], 0.5 * u[0], rtol=1e-13, atol=1e-22)
    assert result.factorizations == 1
    value["edge_tractions"][0]["traction"][0] *= 2
    other = solve_plane(PlaneSolveRequest.model_validate(value))
    assert other.request_hash != result.request_hash and other.revision_hash == result.revision_hash


@pytest.mark.parametrize(
    "change", ["edge", "element", "pattern", "duplicate", "MPC", "clockwise", "thickness", "nu"]
)
def test_bad_references_physics_and_geometry_fail_closed(change):
    value = mesh()
    if change == "edge":
        value["edge_tractions"][0]["edge"] = 4
    elif change == "element":
        value["edge_tractions"][0]["element_id"] = "missing"
    elif change == "pattern":
        value["edge_tractions"][0]["pattern_id"] = "missing"
    elif change == "duplicate":
        value["edge_tractions"] *= 2
    elif change == "MPC":
        value["model"]["constraints"] = [
            dict(id="c1", kind="Equal", node_ids=["n:0:0", "n:1:0"], dofs=["UX"])
        ]
    elif change == "clockwise":
        value["model"]["elements"][0]["node_ids"] = list(
            reversed(value["model"]["elements"][0]["node_ids"])
        )
    elif change == "thickness":
        value["model"]["sections"][0]["thickness"] = 0.0
    else:
        value["model"]["materials"][0].pop("nu")
    with pytest.raises((BackendError, ValidationError)):
        solve_plane(PlaneSolveRequest.model_validate(value))


def test_mixed_frame_active_rotation_and_real_mechanism():
    value = mesh()
    value["model"]["nodes"].append(dict(id="tip", coordinates=[2.0, 1.0, 0.0]))
    value["model"]["sections"].append(
        dict(id="beam-section", kind="frame2d", material_id="m", A=0.01, Iz=1e-5)
    )
    value["model"]["elements"].append(
        dict(id="beam", kind="frame2d", node_ids=["n:1:1", "tip"], section_id="beam-section")
    )
    # Membrane UX/UY connectivity cannot restrain a member's independent RZ.
    with pytest.raises(BackendError) as exc:
        solve_plane(PlaneSolveRequest.model_validate(value))
    assert exc.value.code == "NUMERICAL_INSTABILITY"
    value["model"]["supports"].append(dict(node_id="n:1:1", fixed_dofs=["RZ"]))
    result = solve_plane(PlaneSolveRequest.model_validate(value))
    assert {d.node_id for d in result.dof_map.entries if d.dof == "RZ"} == {"n:1:1", "tip"}
    assert "SHARED_TRANSLATIONS_DO_NOT_TRANSFER_FRAME_ROTATIONS" in result.warnings
    assert len(result.members) == 1 and len(result.members[0].cases[0].samples) == 11


def test_real_cli_roundtrip_and_stable_errors(tmp_path, capsys):
    path = tmp_path / "request.json"
    path.write_text(json.dumps(mesh()), encoding="utf-8")
    assert main(["plane-solve", str(path)]) == 0
    result = PlaneSolveResult.model_validate_json(capsys.readouterr().out)
    completed = subprocess.run(
        [sys.executable, "-m", "fea_backend.cli", "plane-solve", str(path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert PlaneSolveResult.model_validate_json(completed.stdout) == result
    assert main(["plane-solve", str(path) + ".missing"]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "SOURCE_READ_FAILED"
    path.write_text('{"bad":true}', encoding="utf-8")
    assert main(["plane-solve", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "INPUT_SCHEMA_INVALID"
