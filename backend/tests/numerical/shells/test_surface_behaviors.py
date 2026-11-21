"""Independent mechanics of distinct native membrane and Kirchhoff behaviors."""

import math

import numpy as np
import pytest

from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.shell import formulations as f
from fea_backend.solvers.native.shell.kernel import solve
from fea_backend.solvers.native.shell.verification import (
    SURFACE_POLICY,
    compiled,
    surface_benchmark,
)
from tests.numerical.shells.test_mitc4_mechanics import grid, value_at

BEHAVIORS = ("Membrane", "Plate-Thin", "Shell-Thin")


def surface_grid(behavior, nx, ny, **kwargs):
    value = grid(nx, ny, **kwargs)
    value["sections"][0]["behavior"] = behavior
    for e in value["elements"]:
        e["formulation"] = behavior
    return value


@pytest.mark.parametrize("behavior,rank", [("Membrane", 5), ("Plate-Thin", 9), ("Shell-Thin", 14)])
def test_physical_rank_rigid_modes_and_no_artificial_stiffness(behavior, rank):
    data = f.build(2.0, 1.0, 0.1, 2e9, 0.25, behavior)
    np.testing.assert_allclose(data.stiffness, data.stiffness.T, atol=1e-8)
    eigen = np.linalg.eigvalsh(data.stiffness)
    assert np.count_nonzero(eigen > max(eigen) * 1e-10) == rank
    assert min(eigen) >= -max(eigen) * 1e-12
    for j in range(3):
        for is_rotation in (False, True):
            d = np.zeros(24)
            for i, p in enumerate(
                ((0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2.0, 1.0, 0.0), (0.0, 1.0, 0.0))
            ):
                d[6 * i : 6 * i + 3] = np.cross(np.eye(3)[j], p) if is_rotation else np.eye(3)[j]
                if is_rotation:
                    d[6 * i + 3 : 6 * i + 6] = np.eye(3)[j]
            np.testing.assert_allclose(data.stiffness @ d, 0, atol=2e-7)
    assert np.all(data.stiffness[5::6] == 0)
    if behavior == "Membrane":
        assert np.all(data.stiffness[[6 * i + j for i in range(4) for j in (2, 3, 4, 5)]] == 0)
    if behavior == "Plate-Thin":
        assert np.all(data.stiffness[[6 * i + j for i in range(4) for j in (0, 1, 5)]] == 0)


@pytest.mark.parametrize("behavior", ["Plate-Thin", "Shell-Thin"])
@pytest.mark.parametrize(
    "powers", [(2, 0), (0, 2), (1, 1), (3, 0), (2, 1), (1, 2), (0, 3), (3, 1), (1, 3)]
)
def test_adini_exact_polynomial_curvature_and_equilibrium_shear(behavior, powers):
    a, b = 2.0, 1.3
    data = f.build(a, b, 0.1, 2e9, 0.25, behavior)
    i, j = powers

    def derivative(x, y, dx=0, dy=0):
        if i < dx or j < dy:
            return 0.0
        return (
            0.001
            * math.factorial(i)
            / math.factorial(i - dx)
            * math.factorial(j)
            / math.factorial(j - dy)
            * x ** (i - dx)
            * y ** (j - dy)
        )

    d = np.zeros(24)
    for n, (x, y) in enumerate(((0.0, 0.0), (a, 0.0), (a, b), (0.0, b))):
        d[6 * n + 2 : 6 * n + 5] = derivative(x, y), derivative(x, y, 0, 1), -derivative(x, y, 1, 0)
    D = 2e9 * 0.1**3 / (12 * (1 - 0.25**2))
    for xi, eta, _ in f.quadrature(behavior):
        x, y = a * (xi + 1) / 2, b * (eta + 1) / 2
        _, m, k, s = f.operators(data, xi, eta)
        expected = -np.array(
            [derivative(x, y, 2, 0), derivative(x, y, 0, 2), 2 * derivative(x, y, 1, 1)]
        )
        np.testing.assert_allclose(k @ d, expected, atol=2e-16)
        np.testing.assert_allclose(s @ d, 0, atol=1e-16)
        np.testing.assert_allclose(m @ d, 0, atol=1e-16)
        Q = -D * np.array(
            [
                derivative(x, y, 3, 0) + derivative(x, y, 1, 2),
                derivative(x, y, 2, 1) + derivative(x, y, 0, 3),
            ]
        )
        np.testing.assert_allclose(f.shear_recovery(data, xi, eta) @ d, Q, atol=1e-9)


@pytest.mark.parametrize("behavior", BEHAVIORS)
def test_constant_strain_curvature_patch_and_independent_energy(behavior):
    a, b, t, E, nu = 2.0, 1.3, 0.1, 2e9, 0.25
    data = f.build(a, b, t, E, nu, behavior)
    d = np.zeros(24)
    eps = np.array([0.001, -0.003, 0.006])
    kappa = np.array([0.002, 0.003, 0.004])
    for n, (x, y) in enumerate(((0.0, 0.0), (a, 0.0), (a, b), (0.0, b))):
        if behavior != "Plate-Thin":
            d[6 * n : 6 * n + 2] = 0.001 * x + 0.002 * y, -0.003 * y + 0.004 * x
        if behavior != "Membrane":
            d[6 * n + 2 : 6 * n + 5] = (
                -(kappa[0] * x * x + kappa[1] * y * y + kappa[2] * x * y) / 2,
                -kappa[1] * y - kappa[2] * x / 2,
                kappa[0] * x + kappa[2] * y / 2,
            )
    D = E / (1 - nu**2) * np.array([[1, nu, 0], [nu, 1, 0], [0, 0, (1 - nu) / 2]])
    expected = t * eps @ D @ eps if behavior != "Plate-Thin" else 0.0
    expected += t**3 / 12 * kappa @ D @ kappa if behavior != "Membrane" else 0.0
    assert d @ data.stiffness @ d == pytest.approx(expected * a * b, rel=2e-12)
    for xi, eta, _ in f.quadrature(behavior):
        _, m, k, s = f.operators(data, xi, eta)
        np.testing.assert_allclose(m @ d, eps if behavior != "Plate-Thin" else 0.0, atol=1e-16)
        np.testing.assert_allclose(k @ d, kappa if behavior != "Membrane" else 0.0, atol=1e-16)
        np.testing.assert_allclose(s @ d, 0, atol=1e-16)


@pytest.mark.parametrize("behavior", BEHAVIORS)
def test_thickness_and_modulus_scaling(behavior):
    original = f.build(2.0, 1.0, 0.1, 2e9, 0.25, behavior).stiffness
    doubled = f.build(2.0, 1.0, 0.2, 4e9, 0.25, behavior).stiffness
    membrane = [6 * i + j for i in range(4) for j in (0, 1)]
    plate = [6 * i + j for i in range(4) for j in (2, 3, 4)]
    np.testing.assert_allclose(
        doubled[np.ix_(membrane, membrane)], 4 * original[np.ix_(membrane, membrane)]
    )
    np.testing.assert_allclose(doubled[np.ix_(plate, plate)], 16 * original[np.ix_(plate, plate)])


@pytest.mark.parametrize("behavior", BEHAVIORS)
@pytest.mark.parametrize("mixed", [False, True])
def test_analytical_strip_and_shared_beam_transfer(behavior, mixed):
    model = compiled(surface_benchmark(behavior, mixed=mixed), SURFACE_POLICY)
    result = solve(model)
    dof = "UX" if behavior == "Membrane" else "UZ"
    expected = (
        1 / (1e6 + (2e5 if mixed else 0))
        if behavior == "Membrane"
        else -1 / (2 * (1e7 * 0.1**3 / 12 + (200 if mixed else 0)))
    )
    for node in ("n1", "n2"):
        assert value_at(model, result, node, dof) == pytest.approx(expected, rel=2e-10)
    if not mixed:
        expected_dofs = (
            {"UX", "UY"}
            if behavior == "Membrane"
            else (
                {"UZ", "RX", "RY"} if behavior == "Plate-Thin" else {"UX", "UY", "UZ", "RX", "RY"}
            )
        )
        assert {e.dof for e in model.dof_map.entries} == expected_dofs
    if mixed:
        assert len(result.submembers) == 2


@pytest.mark.parametrize("behavior", ["Plate-Thin", "Shell-Thin"])
@pytest.mark.parametrize("load", ["force", "pressure", "selfweight"])
def test_thin_strip_deflection_no_shear_compliance_and_consistent_loads(behavior, load):
    value = surface_benchmark(behavior)
    EI = 1e7 * 0.1**3 / 12
    if load == "force":
        for item in value["loads"]:
            item["force"], item["moment"] = [0, 0, -0.5], [0, 0, 0]
        expected, total = -1 / (3 * EI), 1.0
    elif load == "pressure":
        value["loads"] = [
            dict(
                id="p",
                kind="normal_pressure",
                pattern_id="pattern",
                target_id="shell",
                pressure=1.0,
            )
        ]
        expected, total = -1 / (8 * EI), 1.0
    else:
        value["loads"] = []
        value["gravity"] = [0, 0, -10]
        value["load_patterns"][0]["self_weight_multiplier"] = 1
        expected, total = -100 / (8 * EI), 100.0
    model = compiled(value, SURFACE_POLICY)
    result = solve(model)
    assert value_at(model, result, "n1", "UZ") == pytest.approx(expected, rel=2e-10)
    reaction = sum(
        result.cases[0].reactions[e.index] for e in model.dof_map.entries if e.dof == "UZ"
    )
    moment = sum(result.cases[0].reactions[e.index] for e in model.dof_map.entries if e.dof == "RY")
    assert reaction == pytest.approx(total, rel=2e-10)
    assert moment == pytest.approx(-total * (1 if load == "force" else 0.5), rel=2e-10)
    assert all(p.shear_strain == (0.0, 0.0) for p in result.shells[0].cases[0].points)
    if load == "force":
        for p in result.shells[0].cases[0].points:
            assert p.shear_force == pytest.approx((-1.0, 0.0), abs=1e-10)


@pytest.mark.parametrize("behavior", ["Plate-Thin", "Shell-Thin"])
def test_thin_square_pressure_navier_mesh_convergence(behavior):
    E, nu, t, q = 1e7, 0.3, 0.02, 1.0
    D = E * t**3 / (12 * (1 - nu**2))
    exact = (
        -16
        * q
        / (math.pi**6 * D)
        * sum(
            (-1) ** ((m - 1) // 2 + (n - 1) // 2) / (m * n * (m * m + n * n) ** 2)
            for m in range(1, 121, 2)
            for n in range(1, 121, 2)
        )
    )
    errors = []
    for count in (4, 8, 16):
        value = surface_grid(behavior, count, count, thickness=t, nu=nu)
        supports = []
        for j in range(count + 1):
            for i in range(count + 1):
                if i in (0, count) or j in (0, count):
                    fixed = (
                        ["UZ"]
                        + (["RX"] if i in (0, count) else [])
                        + (["RY"] if j in (0, count) else [])
                    )
                    if behavior == "Shell-Thin":
                        fixed += ["UX", "UY"]
                    supports.append(dict(node_id=f"n:{i}:{j}", fixed_dofs=fixed))
        value["supports"] = supports
        value["loads"] = [
            dict(
                id=f"p{k}",
                kind="normal_pressure",
                pattern_id="pattern",
                target_id=e["id"],
                pressure=q,
            )
            for k, e in enumerate(value["elements"])
        ]
        model = compiled(value, SURFACE_POLICY)
        result = solve(model)
        actual = value_at(model, result, f"n:{count // 2}:{count // 2}", "UZ")
        errors.append(abs(actual / exact - 1))
    assert errors[2] < errors[1] < errors[0]
    assert errors[2] < 0.01, errors


@pytest.mark.parametrize("behavior", BEHAVIORS)
def test_single_element_oblique_and_old_policy_remain_rejected(behavior):
    from uuid import UUID

    from fea_backend.solvers.native.shell.verification import POLICY

    value = surface_benchmark(behavior)
    for mode in ("old-policy", "oblique"):
        if mode == "oblique":
            for node in value["nodes"]:
                node["coordinates"][2] = node["coordinates"][0]
        canonical = CanonicalModel.model_validate(value)
        result = compile_model(
            canonical,
            CompileRequest(
                revision_id=UUID(int=1),
                revision_hash=content_hash(canonical),
                settings=POLICY if mode == "old-policy" else SURFACE_POLICY,
            ),
        )
        assert result.model is None


@pytest.mark.parametrize("behavior,traction", [("Membrane", [0, 0, 1]), ("Plate-Thin", [1, 0, 0])])
@pytest.mark.parametrize("mixed", [False, True])
def test_invalid_surface_load_rejected_even_with_frames(behavior, traction, mixed):
    value = surface_benchmark(behavior, mixed=mixed)
    value["loads"] = [
        dict(
            id="invalid",
            kind="surface_traction",
            pattern_id="pattern",
            target_id="shell",
            coordinate_system="local",
            value=traction,
        )
    ]
    model = compiled(value, SURFACE_POLICY)
    with pytest.raises(BackendError, match="displacement space"):
        solve(model)
