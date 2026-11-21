"""Independent CST/Q4/MITC4 planar geometry, patch, load and convergence tests."""

import math
from uuid import UUID

import numpy as np
import pytest

from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.shell import formulations
from fea_backend.solvers.native.shell import isoparametric as iso
from fea_backend.solvers.native.shell.kernel import solve
from fea_backend.solvers.native.shell.verification import (
    PLANAR_POLICY,
    POLICY,
    SURFACE_POLICY,
    compiled,
    planar_benchmark,
)
from tests.numerical.shells.test_mitc4_mechanics import value_at
from tests.numerical.shells.test_surface_behaviors import surface_grid

TRI = np.array([[0.0, 0.0], [2.0, 0.2], [0.4, 1.1]])
QUADS = (
    np.array([[0.0, 0.0], [2.0, 0.0], [2.5, 1.0], [0.5, 1.0]]),
    np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.3], [0.0, 1.0]]),
    np.array([[0.0, 0.0], [2.0, 0.2], [1.7, 1.3], [-0.3, 0.9]]),
)
SHAPES = [(TRI, "Membrane")] + [(p, b) for p in QUADS for b in ("Membrane", "Shell-Thick")]


def area_centroid(p):
    q = np.roll(p, -1, axis=0)
    cross = p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]
    area = float(sum(cross) / 2)
    centre = np.sum((p + q) * cross[:, None], axis=0) / (6 * area)
    return area, centre


@pytest.mark.parametrize("local,behavior", SHAPES)
def test_planar_physical_rank_and_rigid_motion(local, behavior):
    data = iso.build(local, 0.1, 2e9, 0.25, behavior)
    expected = 3 if len(local) == 3 else (5 if behavior == "Membrane" else 14)
    eigen = np.linalg.eigvalsh(data.stiffness)
    assert np.count_nonzero(eigen > max(eigen) * 1e-10) == expected
    assert min(eigen) >= -max(eigen) * 1e-12
    for j in range(3):
        for rotational in (False, True):
            d = np.zeros(6 * len(local))
            for i, p in enumerate(local):
                d[6 * i : 6 * i + 3] = (
                    np.cross(np.eye(3)[j], np.r_[p, 0]) if rotational else np.eye(3)[j]
                )
                if rotational:
                    d[6 * i + 3 : 6 * i + 6] = np.eye(3)[j]
            np.testing.assert_allclose(data.stiffness @ d, 0, atol=2e-7)
    assert np.all(data.stiffness[5::6] == 0)


@pytest.mark.parametrize("local,behavior", SHAPES)
@pytest.mark.parametrize("mode", ["membrane", "curvature", "shear"])
def test_mapped_membrane_bending_shear_patch_and_energy(local, behavior, mode):
    data = iso.build(local, 0.1, 2e9, 0.25, behavior)
    d = np.zeros(6 * len(local))
    eps = np.array([0.001, -0.003, 0.006])
    kappa = np.array([0.002, 0.003, 0.004])
    gamma = np.array([0.005, -0.003])
    for i, (x, y) in enumerate(local):
        if mode == "membrane":
            d[6 * i : 6 * i + 2] = 0.001 * x + 0.002 * y, -0.003 * y + 0.004 * x
        elif mode == "curvature":
            d[6 * i + 2 : 6 * i + 5] = (
                -(kappa[0] * x * x + kappa[1] * y * y + kappa[2] * x * y) / 2,
                -kappa[1] * y - kappa[2] * x / 2,
                kappa[0] * x + kappa[2] * y / 2,
            )
        else:
            d[6 * i + 2] = gamma @ [x, y]
    D = 2e9 / (1 - 0.25**2) * np.array([[1, 0.25, 0], [0.25, 1, 0], [0, 0, 0.375]])
    area, _ = area_centroid(local)
    expected = (
        0.1 * eps @ D @ eps
        if mode == "membrane"
        else (
            0.1**3 / 12 * kappa @ D @ kappa
            if mode == "curvature" and behavior == "Shell-Thick"
            else (
                5 / 6 * 2e9 / (2 * (1 + 0.25)) * 0.1 * gamma @ gamma
                if mode == "shear" and behavior == "Shell-Thick"
                else 0
            )
        )
    )
    assert d @ data.stiffness @ d == pytest.approx(expected * area, rel=2e-10, abs=1e-7)
    for x, y, _ in iso.quadrature(len(local)):
        _, m, k, s, _ = iso.operators(local, behavior, x, y)
        np.testing.assert_allclose(m @ d, eps if mode == "membrane" else 0, atol=1e-15)
        np.testing.assert_allclose(
            k @ d, kappa if mode == "curvature" and behavior == "Shell-Thick" else 0, atol=1e-15
        )
        np.testing.assert_allclose(
            s @ d, gamma if mode == "shear" and behavior == "Shell-Thick" else 0, atol=1e-15
        )


@pytest.mark.parametrize("local,behavior", SHAPES)
def test_mapped_consistent_uniform_load_and_physical_resultants(local, behavior):
    data = iso.build(local, 0.1, 2e9, 0.25, behavior)
    q = np.array([2.0, -3.0, -4.0 if behavior == "Shell-Thick" else 0.0])
    load = formulations.uniform_load(data, q[:, None])[:, 0].reshape((-1, 6))
    area, c = area_centroid(local)
    np.testing.assert_allclose(load[:, :3].sum(axis=0), q * area, atol=1e-12)
    actual = sum(
        (np.cross(np.r_[p, 0], v[:3]) + v[3:] for p, v in zip(local, load, strict=True)),
        np.zeros(3),
    )
    np.testing.assert_allclose(actual, np.cross(np.r_[c, 0], q * area), atol=1e-12)
    if np.array_equal(local, QUADS[1]):
        np.testing.assert_allclose(load[:, 0], 2 * np.array([0.275, 0.3, 0.3, 0.275]), atol=1e-14)
        assert not np.allclose(load[:, 0], q[0] * area / 4)


@pytest.mark.parametrize(
    "kind,mixed",
    [
        ("triangle-membrane", False),
        ("triangle-membrane", True),
        ("quad-membrane", False),
        ("quad-shell", False),
        ("quad-shell", True),
    ],
)
def test_planar_continuum_and_actual_joint_transfer(kind, mixed):
    model = compiled(planar_benchmark(kind, mixed=mixed), PLANAR_POLICY)
    result = solve(model)
    for node in ("n1", "n2"):
        dof = "UZ" if kind == "quad-shell" else "UX"
        expected = -0.0005 if kind == "quad-shell" else 1 / (1e6 + (2e5 if mixed else 0))
        assert value_at(model, result, node, dof) == pytest.approx(expected, rel=2e-10)
    if kind == "triangle-membrane":
        assert all(len(m.node_ids) == 3 and len(m.cases[0].points) == 1 for m in result.shells)
        assert (
            all(e.dof in {"UX", "UY"} for e in model.dof_map.entries)
            if not mixed
            else len(result.submembers) == 2
        )
    if kind == "quad-shell":
        for member in result.shells:
            for point in member.cases[0].points:
                assert point.curvature == pytest.approx((0.001, 0, 0), abs=1e-12)
                assert point.shear_strain == pytest.approx((0, 0), abs=1e-12)


def distorted_grid(behavior, count, *, triangles=False):
    value = surface_grid(behavior, count, count, nu=0.25, thickness=0.03)
    for node in value["nodes"]:
        x, y, _ = node["coordinates"]
        node["coordinates"] = [
            x + 0.13 / count * math.sin(math.pi * x) * math.sin(2 * math.pi * y),
            y + 0.11 / count * math.sin(2 * math.pi * x) * math.sin(math.pi * y),
            0.0,
        ]
    if triangles:
        source = value["elements"]
        value["elements"] = []
        for e in source:
            a, b, c, d = e["node_ids"]
            value["elements"] += [
                {**e, "id": e["id"] + "a", "node_ids": [a, b, c]},
                {**e, "id": e["id"] + "b", "node_ids": [a, c, d]},
            ]
    return value


@pytest.mark.parametrize("triangles", [False, True])
def test_distorted_membrane_manufactured_elastic_solution_converges(triangles):
    errors = []
    amp, E, nu, t = 1e-5, 1e7, 0.25, 0.03
    for count in (4, 8, 16):
        value = distorted_grid("Membrane", count, triangles=triangles)
        positions = {n["id"]: np.array(n["coordinates"]) for n in value["nodes"]}
        value["supports"] = [
            dict(node_id=f"n:{i}:{j}", fixed_dofs=["UX", "UY"])
            for j in range(count + 1)
            for i in range(count + 1)
            if i in (0, count) or j in (0, count)
        ]
        value["loads"] = []
        for e in value["elements"]:
            x, y, _ = np.mean([positions[n] for n in e["node_ids"]], axis=0)
            sx, sy = math.sin(math.pi * x), math.sin(math.pi * y)
            fx = amp * t * math.pi**2 * (E / (1 - nu**2) + E / (2 * (1 + nu))) * sx * sy
            fy = (
                -amp
                * t
                * math.pi**2
                * (nu * E / (1 - nu**2) + E / (2 * (1 + nu)))
                * math.cos(math.pi * x)
                * math.cos(math.pi * y)
            )
            value["loads"].append(
                dict(
                    id="f" + e["id"],
                    kind="surface_traction",
                    pattern_id="pattern",
                    target_id=e["id"],
                    coordinate_system="global",
                    value=[fx, fy, 0],
                )
            )
        model = compiled(value, PLANAR_POLICY)
        result = solve(model)
        err = []
        for node, p in positions.items():
            exact = amp * math.sin(math.pi * p[0]) * math.sin(math.pi * p[1])
            err.extend(
                [value_at(model, result, node, "UX") - exact, value_at(model, result, node, "UY")]
            )
        errors.append(float(np.sqrt(np.mean(np.array(err) ** 2)) / amp))
    assert errors[2] < errors[1] < errors[0], errors
    assert errors[2] < 0.01, errors


def test_distorted_mitc4_square_pressure_mindlin_navier_converges():
    E, nu, t = 1e7, 0.25, 0.03
    D = E * t**3 / (12 * (1 - nu**2))
    S = 5 / 6 * E / (2 * (1 + nu)) * t
    exact = (
        -16
        / math.pi**2
        * sum(
            (-1) ** ((m - 1) // 2 + (n - 1) // 2)
            / (m * n)
            * (1 / (D * math.pi**4 * (m * m + n * n) ** 2) + 1 / (S * math.pi**2 * (m * m + n * n)))
            for m in range(1, 141, 2)
            for n in range(1, 141, 2)
        )
    )
    errors = []
    for count in (4, 8, 16):
        value = distorted_grid("Shell-Thick", count)
        value["supports"] = []
        for j in range(count + 1):
            for i in range(count + 1):
                if i in (0, count) or j in (0, count):
                    fixed = (
                        ["UX", "UY", "UZ"]
                        + (["RX"] if i in (0, count) else [])
                        + (["RY"] if j in (0, count) else [])
                    )
                    value["supports"].append(dict(node_id=f"n:{i}:{j}", fixed_dofs=fixed))
        value["loads"] = [
            dict(
                id="p" + e["id"],
                kind="normal_pressure",
                pattern_id="pattern",
                target_id=e["id"],
                pressure=1.0,
            )
            for e in value["elements"]
        ]
        model = compiled(value, PLANAR_POLICY)
        result = solve(model)
        errors.append(
            abs(value_at(model, result, f"n:{count // 2}:{count // 2}", "UZ") / exact - 1)
        )
    assert errors[2] < errors[1] < errors[0], errors
    assert errors[2] < 0.01, errors


@pytest.mark.parametrize(
    "mode",
    [
        "concave",
        "crossed",
        "warped",
        "collinear",
        "oblique",
        "thin-general",
        "triangle-bending",
        "old-policy",
        "legacy-policy",
    ],
)
def test_invalid_or_unverified_geometry_fails_before_execution(mode):
    value = planar_benchmark("quad-shell")
    policy = PLANAR_POLICY
    if mode == "concave":
        value["nodes"][2]["coordinates"] = [0.1, 0.1, 0]
    if mode == "crossed":
        value["elements"][0]["node_ids"] = ["n0", "n2", "n1", "n3"]
    if mode == "warped":
        value["nodes"][2]["coordinates"][2] = 0.01
    if mode == "collinear":
        for n in value["nodes"]:
            n["coordinates"][1] = 0
    if mode == "oblique":
        for n in value["nodes"]:
            n["coordinates"][2] = n["coordinates"][0]
    if mode == "thin-general":
        value["elements"][0]["formulation"] = "Shell-Thin"
        value["sections"][0]["behavior"] = "Shell-Thin"
    if mode == "triangle-bending":
        value["elements"][0]["node_ids"] = ["n0", "n1", "n2"]
        value["nodes"] = value["nodes"][:3]
        value["supports"] = value["supports"][:1]
    if mode == "old-policy":
        policy = SURFACE_POLICY
    if mode == "legacy-policy":
        policy = POLICY
    canonical = CanonicalModel.model_validate(value)
    result = compile_model(
        canonical,
        CompileRequest(
            revision_id=UUID(int=1), revision_hash=content_hash(canonical), settings=policy
        ),
    )
    assert result.model is None


def test_low_level_general_map_never_absolutizes_negative_jacobian():
    with pytest.raises(BackendError):
        iso.build(
            np.array([[0.0, 0.0], [1.0, 0.0], [0.1, 0.1], [0.0, 1.0]]),
            0.1,
            1e7,
            0.25,
            "Shell-Thick",
        )


def test_cst_and_q4_membranes_share_one_physical_system():
    value = surface_grid("Membrane", 3, 1, nu=0.0)
    source = value["elements"]
    value["elements"] = []
    for i, e in enumerate(source):
        a, b, c, d = e["node_ids"]
        value["elements"] += (
            [e]
            if i == 1
            else [
                {**e, "id": e["id"] + "a", "node_ids": [a, b, c]},
                {**e, "id": e["id"] + "b", "node_ids": [a, c, d]},
            ]
        )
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
    model = compiled(value, PLANAR_POLICY)
    result = solve(model)
    for node in value["nodes"]:
        assert value_at(model, result, node["id"], "UX") == pytest.approx(
            node["coordinates"][0] / 1e6, abs=1e-12
        )
    assert {m.formulation for m in result.shells} == {"q4_membrane", "cst_membrane"}
