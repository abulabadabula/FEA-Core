"""Independent patch, continuum solutions, orientation and load-transfer benchmarks."""

from copy import deepcopy
from uuid import UUID

import numpy as np
import pytest

from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.shell import elements
from fea_backend.solvers.native.shell.kernel import solve
from fea_backend.solvers.native.shell.verification import POLICY, benchmark_model, compiled

DOFS = ("UX", "UY", "UZ", "RX", "RY", "RZ")


def value_at(model, result, node, dof):
    return result.cases[0].displacements[
        next(e.index for e in model.dof_map.entries if e.node_id == node and e.dof == dof)
    ]


def grid(nx, ny, *, thickness=0.1, nu=0.0):
    value = benchmark_model()
    value["sections"][0]["thickness"] = thickness
    value["materials"][0]["nu"] = nu
    value["nodes"] = [
        dict(id=f"n:{i}:{j}", coordinates=[i / nx, j / ny, 0])
        for j in range(ny + 1)
        for i in range(nx + 1)
    ]
    value["elements"] = [
        dict(
            id=f"s:{i}:{j}",
            kind="surface",
            formulation="Shell-Thick",
            section_id="section",
            node_ids=[f"n:{i}:{j}", f"n:{i + 1}:{j}", f"n:{i + 1}:{j + 1}", f"n:{i}:{j + 1}"],
        )
        for j in range(ny)
        for i in range(nx)
    ]
    value["supports"] = [dict(node_id=f"n:0:{j}", fixed_dofs=list(DOFS)) for j in range(ny + 1)]
    value["loads"] = []
    return value


@pytest.mark.parametrize("mode", ["membrane", "bending", "shear"])
def test_mitc4_constant_strain_patch(mode):
    element = elements.build(2.0, 1.0, 0.1, 2e9, 0.25)
    d = np.zeros(24)
    for i, (x, y) in enumerate(((0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (0.0, 1.0))):
        if mode == "membrane":
            d[6 * i : 6 * i + 2] = [0.001 * x + 0.002 * y, -0.003 * y + 0.004 * x]
        elif mode == "bending":
            # Constant cylindrical curvature, zero MITC transverse shear.
            d[6 * i + 2] = -0.002 * x * x / 2
            d[6 * i + 4] = 0.002 * x
        else:
            d[6 * i + 2] = 0.005 * x - 0.003 * y
    for x, y in elements.GAUSS:
        _, Bm, Bb, Bs = elements.operators(2.0, 1.0, x, y)
        np.testing.assert_allclose(
            Bm @ d, [0.001, -0.003, 0.006] if mode == "membrane" else 0, atol=1e-15
        )
        np.testing.assert_allclose(Bb @ d, [0.002, 0, 0] if mode == "bending" else 0, atol=1e-15)
        np.testing.assert_allclose(Bs @ d, [0.005, -0.003] if mode == "shear" else 0, atol=1e-15)
    if mode == "bending":
        expected = (2e9 * 0.1**3 / (12 * (1 - 0.25**2))) * 0.002**2 * 2
        assert d @ element.stiffness @ d == pytest.approx(expected, rel=1e-10)


def test_mitc4_rigid_body_modes_and_no_drilling_penalty():
    element = elements.build(2.0, 1.0, 0.1, 2e9, 0.25)
    for j in range(3):
        for rotation in (False, True):
            d = np.zeros(24)
            for i, point in enumerate(
                ((0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2.0, 1.0, 0.0), (0.0, 1.0, 0.0))
            ):
                if rotation:
                    omega = np.eye(3)[j]
                    d[6 * i : 6 * i + 3] = np.cross(omega, point)
                    d[6 * i + 3 : 6 * i + 6] = omega
                else:
                    d[6 * i + j] = 1
            np.testing.assert_allclose(element.stiffness @ d, 0, atol=2e-7)
    assert np.all(element.stiffness[5::6, :] == 0)
    eigen = np.linalg.eigvalsh(element.stiffness)
    assert np.count_nonzero(eigen > max(eigen) * 1e-10) == 14


@pytest.mark.parametrize("mixed", [False, True])
@pytest.mark.parametrize("thickness", [0.01, 0.1, 0.25])
def test_mitc4_cantilever_moment_and_beam_shell_load_transfer(mixed, thickness):
    value = benchmark_model(mixed=mixed)
    value["sections"][0]["thickness"] = thickness
    model = compiled(value)
    result = solve(model)
    rigidity = 1e7 * thickness**3 / 12 + (200 if mixed else 0)
    for node in ("n1", "n2"):
        assert value_at(model, result, node, "UZ") == pytest.approx(-1 / (2 * rigidity), rel=2e-10)
        assert value_at(model, result, node, "RY") == pytest.approx(1 / rigidity, rel=2e-10)
    assert result.factorizations == 1
    if mixed:
        shell_moment = result.shells[0].cases[0].points[0].bending_moment[0]
        assert shell_moment == pytest.approx((1e7 * thickness**3 / 12) / rigidity, rel=2e-10)
        assert len(result.submembers) == 2
    else:
        assert all(e.dof != "RZ" for e in model.dof_map.entries)


@pytest.mark.parametrize("thickness", [0.01, 0.1, 0.4])
def test_mitc4_point_force_strip_converges_with_physical_shear(thickness):
    E = 1e7
    force = 0.001
    EI = E * thickness**3 / 12
    S = 5 / 6 * (E / 2) * thickness
    expected = -force * (1 / (3 * EI) + 1 / S)
    errors = []
    for count in (2, 4, 8, 16):
        value = grid(count, 1, thickness=thickness)
        value["loads"] = [
            dict(
                id=f"f{j}",
                kind="nodal",
                pattern_id="pattern",
                target_id=f"n:{count}:{j}",
                force=[0, 0, -force / 2],
                moment=[0, 0, 0],
            )
            for j in (0, 1)
        ]
        model = compiled(value)
        result = solve(model)
        observed = value_at(model, result, f"n:{count}:0", "UZ")
        errors.append(abs(observed - expected))
    assert all(b < a * 0.3 for a, b in zip(errors, errors[1:], strict=False))
    assert errors[-1] / abs(expected) < 0.002


def navier_midpoint(thickness):
    # Independent double Fourier solution, unit square, uniform q=-1,
    # hard simply-supported Mindlin plate: w_mn=q_mn/(D*k^4)+q_mn/(S*k^2).
    odd = np.arange(1, 202, 2, dtype=float)
    m, n = np.meshgrid(odd, odd)
    waves = np.pi**2 * (m * m + n * n)
    D = 1e7 * thickness**3 / (12 * (1 - 0.3**2))
    S = 5 / 6 * 1e7 / (2 * 1.3) * thickness
    sign = np.sin(m * np.pi / 2) * np.sin(n * np.pi / 2)
    return float(np.sum(-16 / (np.pi**2 * m * n) * (1 / (D * waves**2) + 1 / (S * waves)) * sign))


def test_mitc4_uniform_square_pressure_navier_convergence():
    expected = navier_midpoint(0.01)
    errors = []
    for count in (4, 8, 16):
        value = grid(count, count, thickness=0.01, nu=0.3)
        value["supports"] = []
        for j in range(count + 1):
            for i in range(count + 1):
                fixed = ["UX", "UY"]
                if i in (0, count) or j in (0, count):
                    fixed.append("UZ")
                if i in (0, count):
                    fixed.append("RX")
                if j in (0, count):
                    fixed.append("RY")
                value["supports"].append(dict(node_id=f"n:{i}:{j}", fixed_dofs=fixed))
        value["loads"] = [
            dict(
                id=f"p{i}",
                kind="normal_pressure",
                pattern_id="pattern",
                target_id=e["id"],
                pressure=1.0,
            )
            for i, e in enumerate(value["elements"])
        ]
        model = compiled(value)
        result = solve(model)
        midpoint = value_at(model, result, f"n:{count // 2}:{count // 2}", "UZ")
        errors.append(abs(midpoint - expected))
    assert errors[1] < errors[0] and errors[2] < errors[1]
    assert errors[-1] / abs(expected) < 0.01


@pytest.mark.parametrize(
    "R",
    [
        [[0, -1, 0], [1, 0, 0], [0, 0, 1]],
        [[1, 0, 0], [0, 0, -1], [0, 1, 0]],
        [[0, 0, 1], [0, 1, 0], [-1, 0, 0]],
        [[0.8, -0.6, 0], [0.6, 0.8, 0], [0, 0, 1]],
    ],
)
def test_mitc4_spatial_cartesian_orientation_covariance(R):
    original = benchmark_model(mixed=True)
    model0 = compiled(original)
    result0 = solve(model0)
    rotated = deepcopy(original)
    R = np.asarray(R)
    for node in rotated["nodes"]:
        node["coordinates"] = (R @ node["coordinates"]).tolist()
    for load in rotated["loads"]:
        load["force"] = (R @ load["force"]).tolist()
        load["moment"] = (R @ load["moment"]).tolist()
    # Rotate the beam section reference vector as well as geometry/load vectors.
    # Otherwise a non-square beam physically changes Iy/Iz orientation.
    settings = POLICY.model_copy(update={"reference_axis": tuple(R @ np.array([0.0, 1.0, 0.0]))})
    model = compiled(rotated, settings)
    result = solve(model)
    for node in ("n1", "n2"):
        for dofs in (DOFS[:3], DOFS[3:]):
            a = np.array([value_at(model0, result0, node, d) for d in dofs])
            b = np.array([value_at(model, result, node, d) for d in dofs])
            np.testing.assert_allclose(b, R @ a, atol=1e-12, rtol=2e-10)


def test_mitc4_normal_reversal_swaps_physical_top_and_bottom():
    value = benchmark_model()
    model0 = compiled(value)
    result0 = solve(model0)
    value["elements"][0]["node_ids"] = ["n0", "n3", "n2", "n1"]
    model = compiled(value)
    result = solve(model)
    np.testing.assert_allclose(
        result.cases[0].displacements, result0.cases[0].displacements, rtol=2e-10, atol=1e-12
    )
    old = result0.shells[0]
    new = result.shells[0]

    def global_stress(R, stress):
        s = np.array([[stress[0], stress[2], 0], [stress[2], stress[1], 0], [0, 0, 0]])
        return np.asarray(R).T @ s @ np.asarray(R)

    for point in new.cases[0].points:
        reference = min(
            old.cases[0].points,
            key=lambda p: np.linalg.norm(np.asarray(p.coordinates) - point.coordinates),
        )
        np.testing.assert_allclose(
            global_stress(new.local_axes, point.top_stress),
            global_stress(old.local_axes, reference.bottom_stress),
            atol=1e-8,
            rtol=2e-10,
        )


@pytest.mark.parametrize("kind", ["Shell-Thin", "Membrane", "Plate-Thin"])
def test_mitc4_does_not_alias_other_shell_behaviors(kind):
    value = benchmark_model()
    value["elements"][0]["formulation"] = kind
    value["sections"][0]["behavior"] = kind
    canonical = CanonicalModel.model_validate(value)
    result = compile_model(
        canonical,
        CompileRequest(
            revision_id=UUID(int=23), revision_hash=content_hash(canonical), settings=POLICY
        ),
    )
    assert result.model is None
    assert any(i.code == "UNSUPPORTED_FEATURE" for i in result.report.issues)


@pytest.mark.parametrize("kind", ["warped", "oblique", "triangle", "drilling", "default-policy"])
def test_mitc4_invalid_or_unverified_inputs_are_rejected(kind):
    value = benchmark_model()
    settings = POLICY
    if kind == "warped":
        value["nodes"][2]["coordinates"][2] = 0.01
    if kind == "oblique":
        for node in value["nodes"]:
            node["coordinates"][2] = 0.1 * node["coordinates"][1]
    if kind == "triangle":
        value["elements"][0]["node_ids"] = ["n0", "n1", "n2"]
    if kind == "drilling":
        value["loads"][0]["moment"] = [0, 0, 1]
    if kind == "default-policy":
        settings = CompileSettings()
    canonical = CanonicalModel.model_validate(value)
    result = compile_model(
        canonical,
        CompileRequest(
            revision_id=UUID(int=23), revision_hash=content_hash(canonical), settings=settings
        ),
    )
    assert result.model is None


def test_mitc4_unrestrained_mode_is_not_stabilized():
    value = benchmark_model(mixed=True)
    # Releasing the beam RZ end leaves its joint drilling rotation without
    # stiffness: the shell cannot supply an artificial drilling spring.
    value["elements"][1]["releases_j"] = ["RZ"]
    with pytest.raises(BackendError) as error:
        solve(compiled(value))
    assert error.value.code == "NUMERICAL_INSTABILITY"


def folded_document():
    value = benchmark_model()
    value["nodes"] += [dict(id="n4", coordinates=[0, 0, 1]), dict(id="n5", coordinates=[1, 0, 1])]
    value["elements"].append(
        dict(
            id="wall",
            kind="surface",
            formulation="Shell-Thick",
            section_id="section",
            node_ids=["n0", "n1", "n5", "n4"],
        )
    )
    value["supports"].append(dict(node_id="n4", fixed_dofs=list(DOFS)))
    value["loads"] = [
        dict(
            id="tip",
            kind="nodal",
            pattern_id="pattern",
            target_id="n2",
            force=[0, 0, -1],
            moment=[0, 0, 0],
        )
    ]
    return value


def test_mitc4_folded_surfaces_preserve_exact_rigid_motion_without_drilling_springs():
    value = folded_document()
    value["loads"] = []
    value["supports"] = [dict(node_id=n["id"], fixed_dofs=list(DOFS)) for n in value["nodes"]]
    preliminary = compiled(value)
    position = {n["id"]: np.asarray(n["coordinates"]) for n in value["nodes"]}
    omega = np.array([0.001, 0.002, 0.003])
    shift = np.array([0.01, -0.02, 0.03])
    prescribed = []
    for entry in preliminary.dof_map.entries:
        vector = np.r_[shift + np.cross(omega, position[entry.node_id]), omega]
        prescribed.append(
            dict(node_id=entry.node_id, dof=entry.dof, value=float(vector[DOFS.index(entry.dof)]))
        )
    settings = CompileSettings.model_validate(
        {**POLICY.model_dump(mode="json"), "prescribed_displacements": prescribed}
    )
    model = compiled(value, settings)
    result = solve(model)
    assert len([e for e in model.dof_map.entries if e.node_id == "n1"]) == 6
    assert result.factorizations == 0
    np.testing.assert_allclose(result.cases[0].reactions, 0, atol=1e-7)


@pytest.mark.parametrize("setting", [{"length_tolerance": 1.0}, {"jacobian_tolerance": 0.3}])
def test_mitc4_respects_frozen_geometry_tolerances(setting):
    value = CanonicalModel.model_validate(benchmark_model())
    result = compile_model(
        value,
        CompileRequest(
            revision_id=UUID(int=23),
            revision_hash=content_hash(value),
            settings=POLICY.model_copy(update=setting),
        ),
    )
    assert result.model is None
    assert any(i.code == "SHELL_GEOMETRY_INVALID" for i in result.report.issues)
