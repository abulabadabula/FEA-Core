"""Independent closed forms and covariance; vendor comparison is additional evidence."""

from copy import deepcopy

import numpy as np
import pytest

from fea_backend.domain.compilation import CompileSettings
from fea_backend.errors import BackendError
from fea_backend.solvers.native.frame3d.elements import condense, stiffness, transformation
from fea_backend.solvers.native.frame3d.kernel import solve
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled

E, G, A, IY, IZ, J, L = 200e9, 200e9 / 2.6, 0.01, 4e-6, 8e-6, 1e-5, 3.0
DOFS = ["UX", "UY", "UZ", "RX", "RY", "RZ"]


def tip_response(load):
    fx, fy, fz, mx, my, mz = load
    return np.array(
        [
            fx * L / (E * A),
            fy * L**3 / (3 * E * IZ) + mz * L**2 / (2 * E * IZ),
            fz * L**3 / (3 * E * IY) - my * L**2 / (2 * E * IY),
            mx * L / (G * J),
            -fz * L**2 / (2 * E * IY) + my * L / (E * IY),
            fy * L**2 / (2 * E * IZ) + mz * L / (E * IZ),
        ]
    )


@pytest.mark.parametrize("direction", range(6))
def test_native3d_six_actions_and_reactions(direction):
    value = benchmark_model()
    load = np.eye(6)[direction] * 1000
    value["loads"][0].update(force=load[:3].tolist(), moment=load[3:].tolist())
    result = solve(compiled(value))
    np.testing.assert_allclose(
        result.cases[0].displacements[6:], tip_response(load), rtol=2e-11, atol=1e-13
    )
    reaction = -load.copy()
    reaction[3:] -= np.cross([L, 0, 0], load[:3])
    np.testing.assert_allclose(result.cases[0].reactions[:6], reaction, rtol=2e-11, atol=1e-8)
    assert result.factorizations == 1


@pytest.mark.parametrize(
    "end,base_y,base_z",
    [
        ([3, 0, 0], [0, 1, 0], [0, 0, 1]),
        ([-3, 0, 0], [0, 1, 0], [0, 0, -1]),
        ([0, 3, 0], [1, 0, 0], [0, 0, -1]),
        ([0, -3, 0], [1, 0, 0], [0, 0, 1]),
        ([0, 0, 3], [0, 1, 0], [-1, 0, 0]),
        ([0, 0, -3], [0, 1, 0], [1, 0, 0]),
        ([1.8, 2.4, 0], [-0.8, 0.6, 0], [0, 0, 1]),
    ],
)
@pytest.mark.parametrize("angle", [0.0, np.pi / 6, -np.pi / 2])
def test_native3d_rotated_nonsquare_section(end, base_y, base_z, angle):
    value = benchmark_model()
    value["nodes"][1]["coordinates"] = end
    value["elements"][0]["rotation"] = angle
    force, moment = np.array([123.0, -1000.0, 321.0]), np.array([90.0, -50.0, 80.0])
    value["loads"][0].update(force=force.tolist(), moment=moment.tolist())
    y, z = np.asarray(base_y), np.asarray(base_z)
    c, s = np.cos(angle), np.sin(angle)
    axes = np.array([np.asarray(end) / L, c * y + s * z, -s * y + c * z])
    local = tip_response(np.r_[axes @ force, axes @ moment])
    expected = np.r_[axes.T @ local[:3], axes.T @ local[3:]]
    result = solve(compiled(value))
    np.testing.assert_allclose(result.cases[0].displacements[6:], expected, rtol=2e-10, atol=1e-13)
    np.testing.assert_allclose(result.submembers[0].local_axes, axes, rtol=0, atol=2e-12)
    np.testing.assert_allclose(
        result.submembers[0].cases[0].samples[-1].local_translation,
        local[:3],
        rtol=2e-10,
        atol=1e-13,
    )


def test_native3d_near_parallel_reference_axis():
    value = benchmark_model()
    value["nodes"][1]["coordinates"] = [3e-8, 3, 0]
    model = compiled(value)
    axes = np.asarray(model.elements[0].local_axes)
    np.testing.assert_allclose(axes @ axes.T, np.eye(3), atol=2e-12)
    assert np.linalg.det(axes) == pytest.approx(1, abs=2e-12)
    assert solve(model).cases[0].free_residual_relative < 1e-12


@pytest.mark.parametrize("direction,inertia", [(1, IZ), (2, IY)])
@pytest.mark.parametrize("released", [False, True])
def test_native3d_udl_exact_fields_and_double_hinges(direction, inertia, released):
    value = benchmark_model()
    q = [0, 0, 0]
    q[direction] = -500
    value["loads"] = [
        dict(
            id="udl:1",
            kind="uniform_frame",
            pattern_id="pattern:1",
            target_id="member:1",
            coordinate_system="local",
            value=q,
        )
    ]
    if released:
        release = "RZ" if direction == 1 else "RY"
        value["elements"][0].update(releases_i=[release], releases_j=[release])
        value["supports"] = [dict(node_id=n, fixed_dofs=DOFS) for n in ("node:i", "node:j")]
    result = solve(compiled(value), stations=9)
    case = result.submembers[0].cases[0]
    for sample in case.samples:
        x = sample.station
        expected = (
            -500 * x * (L**3 - 2 * L * x * x + x**3) / (24 * E * inertia)
            if released
            else -500 * x * x * (6 * L * L - 4 * L * x + x * x) / (24 * E * inertia)
        )
        assert sample.local_translation[direction] == pytest.approx(expected, rel=2e-11, abs=1e-13)
    if released:
        assert result.cases[0].reactions[direction] == pytest.approx(500 * L / 2, abs=1e-8)
        rotation = 5 if direction == 1 else 4
        assert case.end_actions[rotation] == pytest.approx(0, abs=1e-8)
        assert case.end_actions[6 + rotation] == pytest.approx(0, abs=1e-8)
        assert case.local_joint_displacements[rotation] == 0
        assert result.factorizations == 0


@pytest.mark.parametrize("radius", [0.02, 0.05, 0.1])
def test_native3d_round_shaft(radius):
    value = benchmark_model()
    value["sections"][0].update(
        A=np.pi * radius**2,
        Iy=np.pi * radius**4 / 4,
        Iz=np.pi * radius**4 / 4,
        J=np.pi * radius**4 / 2,
    )
    value["loads"][0].update(force=[0, 0, 0], moment=[500, 0, 0])
    result = solve(compiled(value))
    assert result.cases[0].displacements[9] == pytest.approx(
        500 * L / (G * np.pi * radius**4 / 2), rel=2e-11
    )
    assert result.submembers[0].cases[0].samples[5].local_moment[0] == pytest.approx(500, abs=1e-8)


def test_native3d_multiple_rhs_and_affine_combination_boundary():
    value = benchmark_model()
    value["load_cases"].append(
        dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="pattern:1", factor=2)])
    )
    value["load_combinations"] = [
        dict(id="combo:1", kind="linear_add", cases=[dict(case_id="case:1", factor=3)])
    ]
    result = solve(compiled(value))
    assert result.factorizations == 1
    assert [c.displacements[7] for c in result.cases] == pytest.approx(
        [-0.005625, -0.01125, -0.016875]
    )
    settings = CompileSettings.model_validate(
        dict(prescribed_displacements=[dict(node_id="node:i", dof="UY", value=0.002)])
    )
    with pytest.raises(BackendError, match="scale nonzero settlements"):
        solve(compiled(value, settings))


def test_native3d_settlement_superposition_and_fully_prescribed_reactions():
    value = benchmark_model()
    settings = CompileSettings.model_validate(
        dict(prescribed_displacements=[dict(node_id="node:i", dof="UY", value=0.002)])
    )
    result = solve(compiled(value, settings))
    assert result.cases[0].displacements[7] == pytest.approx(0.002 - 0.005625, rel=2e-11)
    value["supports"].append(dict(node_id="node:j", fixed_dofs=DOFS))
    value["loads"] = []
    result = solve(compiled(value, settings))
    assert result.factorizations == 0
    assert result.cases[0].reactions[1] == pytest.approx(12 * E * IZ * 0.002 / L**3, rel=2e-11)


@pytest.mark.parametrize("direction,area,inertia", [(1, 0.002, IZ), (2, 0.004, IY)])
@pytest.mark.parametrize("length", [0.25, 3.0, 100.0])
def test_timoshenko_explicit_shear_areas_and_slender_limit(direction, area, inertia, length):
    # Different Ay/Az catches the axis swap in legacy beam_element.py/tim.
    k = stiffness(length, E, G, A, IY, IZ, J, shear_areas=(0.002, 0.004))
    f = np.zeros(6)
    f[direction] = 1000
    d = np.linalg.solve(k[6:, 6:], f)
    expected = 1000 * length**3 / (3 * E * inertia) + 1000 * length / (G * area)
    assert d[direction] == pytest.approx(expected, rel=2e-11)
    eb = 1000 * length**3 / (3 * E * inertia)
    assert (d[direction] - eb) / eb == pytest.approx(
        3 * E * inertia / (G * area * length**2), rel=2e-6
    )


def test_native3d_rigid_motion_patch_and_invalid_parameters():
    k = stiffness(L, E, G, A, IY, IZ, J)
    for axis in range(3):
        d = np.zeros(12)
        d[axis] = d[6 + axis] = 1
        np.testing.assert_allclose(k @ d, 0, atol=1e-8)
        d[:] = 0
        omega = np.eye(3)[axis]
        d[3:6] = d[9:12] = omega
        d[6:9] = np.cross(omega, [L, 0, 0])
        np.testing.assert_allclose(k @ d, 0, atol=1e-8)
    for shear in ((0, 0.002), (-1, 0.002), (float("nan"), 0.002)):
        with pytest.raises(BackendError):
            stiffness(L, E, G, A, IY, IZ, J, shear_areas=shear)
    with pytest.raises(BackendError):
        transformation(np.diag([1, 1, -1]))
    with pytest.raises(BackendError):
        condense(k, (3, 9))


def test_native3d_stiffness_matches_independent_strain_energy_integration():
    integrated = np.zeros((12, 12))
    points, weights = np.polynomial.legendre.leggauss(3)
    for coordinate, weight in zip(points, weights, strict=True):
        t = (coordinate + 1) / 2
        B = np.zeros((4, 12))
        B[0, [0, 6]] = [-1 / L, 1 / L]
        B[1, [3, 9]] = [-1 / L, 1 / L]
        second = np.array(
            [(-6 + 12 * t) / L**2, (-4 + 6 * t) / L, (6 - 12 * t) / L**2, (-2 + 6 * t) / L]
        )
        B[2, [1, 5, 7, 11]] = second
        B[3, [2, 4, 8, 10]] = second * [1, -1, 1, -1]
        integrated += B.T @ np.diag([E * A, G * J, E * IZ, E * IY]) @ B * weight * L / 2
    np.testing.assert_allclose(stiffness(L, E, G, A, IY, IZ, J), integrated, rtol=2e-14, atol=1e-8)


@pytest.mark.parametrize("direction", range(6))
def test_native3d_prescribed_rigid_motion_all_six_directions(direction):
    value = benchmark_model()
    value["loads"] = []
    input_value = 0.002
    settings = CompileSettings.model_validate(
        dict(
            prescribed_displacements=[
                dict(node_id="node:i", dof=DOFS[direction], value=input_value)
            ]
        )
    )
    result = solve(compiled(value, settings))
    root = np.eye(6)[direction] * input_value
    tip = root.copy()
    tip[:3] += np.cross(root[3:], [L, 0, 0])
    np.testing.assert_allclose(
        result.cases[0].displacements, np.r_[root, tip], rtol=2e-11, atol=1e-13
    )
    np.testing.assert_allclose(result.cases[0].reactions, 0, atol=1e-8)


def test_native3d_split_opt_in_matches_explicit_source_segments():
    value = benchmark_model()
    value["nodes"] += [
        dict(id="node:m", coordinates=[1.5, 0, 0]),
        dict(id="node:k", coordinates=[1.5, 0, 2]),
    ]
    value["elements"].append(
        dict(id="member:branch", kind="frame3d", node_ids=["node:m", "node:k"], section_id="sec:1")
    )
    value["supports"].append(dict(node_id="node:k", fixed_dofs=DOFS))
    model = compiled(value)
    with pytest.raises(BackendError) as error:
        solve(model)
    assert error.value.code == "PHYSICAL_MEMBER_SPLIT_REQUIRES_OPT_IN"
    result = solve(model, split_at_existing_nodes=True)
    explicit = deepcopy(value)
    explicit["elements"][0]["node_ids"] = ["node:i", "node:m"]
    explicit["elements"].append(
        dict(id="member:second", kind="frame3d", node_ids=["node:m", "node:j"], section_id="sec:1")
    )
    reference = solve(compiled(explicit))
    np.testing.assert_allclose(
        result.cases[0].displacements, reference.cases[0].displacements, rtol=2e-11, atol=1e-13
    )
    assert len(result.submembers) == 3


def test_native3d_mechanism_fails_without_artificial_supports():
    value = benchmark_model()
    value["elements"][0]["releases_i"] = ["RZ"]
    with pytest.raises(BackendError) as error:
        solve(compiled(value))
    assert error.value.code == "NUMERICAL_INSTABILITY"


def test_native3d_cross_engine_common_subset():
    # Optional reference, not used to produce any analytical expected values above.
    from fea_backend.solvers.pynite_adapter.engine import solve as solve_pynite

    value = benchmark_model()
    value["nodes"][1]["coordinates"] = [1.8, 2.4, 0]
    value["elements"][0]["rotation"] = 0.37
    value["loads"][0].update(force=[100, -1000, 300], moment=[10, 20, -30])
    model = compiled(value)
    native, vendor = solve(model), solve_pynite(model, ("case:1",))
    np.testing.assert_allclose(
        native.cases[0].displacements, vendor.cases[0].displacements, rtol=2e-10, atol=1e-13
    )
    np.testing.assert_allclose(
        native.cases[0].reactions, vendor.cases[0].reactions, rtol=2e-10, atol=1e-8
    )
