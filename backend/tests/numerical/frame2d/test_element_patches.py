"""Independent element patches and exact prismatic-load mesh invariance.

Element actions/energies are closed-form continuum values, not generated from a
second stiffness implementation. The 3e-13 relative tolerance permits ordinary
float64 arithmetic; zero actions allow 2e-8 N or N m cancellation. Rigid-motion
residual bounds scale with machine epsilon and element algebra magnitudes.
The 1/2/4/8-element UDL check is exact-problem invariance, not general convergence.
"""

import numpy as np
import pytest
from test_analytical import IZ, E, beam_model, compile_input, index

from fea_backend.solvers.native.elements import (
    condense,
    frame_stiffness,
    truss_stiffness,
    uniform_load,
)
from fea_backend.solvers.native.kernel import sample_element, solve

LENGTHS = (0.3, 2.75, 19.0)
EA = 13e6
EI = 2.3e4
REL = 3e-13
ACTION_ABS = 2e-8


@pytest.mark.parametrize("length", LENGTHS)
@pytest.mark.parametrize("frame", (False, True))
def test_element_symmetry_and_three_planar_rigid_motion_null_modes(length, frame):
    if frame:
        stiffness = frame_stiffness(length, EA, EI)
        modes = np.array(
            [
                [1.0, 0.0, 0.0, 1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0, 0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0, 0.0, length, 1.0],
            ]
        ).T
    else:
        stiffness = truss_stiffness(length, EA)
        modes = np.array([[1.0, 0.0, 1.0, 0.0], [0.0, 1.0, 0.0, 1.0], [0.0, 0.0, 0.0, length]]).T
    np.testing.assert_array_equal(stiffness, stiffness.T)
    bound = (
        32
        * np.finfo(np.float64).eps
        * np.linalg.norm(stiffness, ord=np.inf)
        * np.linalg.norm(modes, ord=np.inf)
    )
    np.testing.assert_allclose(stiffness @ modes, 0.0, rtol=0.0, atol=bound)


@pytest.mark.parametrize("length", LENGTHS)
@pytest.mark.parametrize("frame", (False, True))
def test_constant_axial_strain_patch_actions_and_continuum_energy(length, frame):
    strain = 0.0017
    displacement = np.zeros(6 if frame else 4)
    right_axial = 3 if frame else 2
    # Include a rigid axial translation, which must not contribute strain energy.
    displacement[0] = 0.002
    displacement[right_axial] = 0.002 + strain * length
    expected = np.zeros_like(displacement)
    expected[0], expected[right_axial] = -EA * strain, EA * strain
    stiffness = frame_stiffness(length, EA, EI) if frame else truss_stiffness(length, EA)
    actions = stiffness @ displacement
    np.testing.assert_allclose(actions, expected, rtol=REL, atol=ACTION_ABS)
    energy = float(displacement @ actions / 2)
    assert energy == pytest.approx(EA * strain**2 * length / 2, rel=REL)


@pytest.mark.parametrize("length", LENGTHS)
@pytest.mark.parametrize("curvature", (-0.0031, 0.0031))
def test_constant_curvature_patch_has_pure_end_moments_and_exact_energy(length, curvature):
    # v(x)=v0+theta0*x+curvature*x**2/2; theta=v'.
    v0, theta0 = 0.0013, -0.002
    displacement = np.array(
        [
            0.0,
            v0,
            theta0,
            0.0,
            v0 + theta0 * length + curvature * length**2 / 2,
            theta0 + curvature * length,
        ]
    )
    expected = np.array([0.0, 0.0, -EI * curvature, 0.0, 0.0, EI * curvature])
    actions = frame_stiffness(length, EA, EI) @ displacement
    np.testing.assert_allclose(actions, expected, rtol=REL, atol=ACTION_ABS)
    assert float(displacement @ actions / 2) == pytest.approx(
        EI * curvature**2 * length / 2, rel=REL
    )


@pytest.mark.parametrize("length", LENGTHS)
def test_consistent_uniform_load_resultants_and_polynomial_virtual_work(length):
    distributed = np.array([[7.3, -12.0, 0.0], [-19.0, 0.0, 23.0]])
    load = uniform_load(length, distributed, True)
    assert load.shape == (6, 3)
    np.testing.assert_allclose(load[0] + load[3], distributed[0] * length, rtol=REL)
    np.testing.assert_allclose(load[1] + load[4], distributed[1] * length, rtol=REL)
    # Net moment about I, including the moment of the shear applied at J.
    np.testing.assert_allclose(
        load[2] + load[5] + length * load[4],
        distributed[1] * length**2 / 2,
        rtol=REL,
        atol=ACTION_ABS,
    )
    # Work on v=x**2 and v=x**3 matches the exact distributed-load integrals.
    quadratic = np.array([0.0, 0.0, 0.0, 0.0, length**2, 2 * length])
    cubic = np.array([0.0, 0.0, 0.0, 0.0, length**3, 3 * length**2])
    np.testing.assert_allclose(quadratic @ load, distributed[1] * length**3 / 3, rtol=REL)
    np.testing.assert_allclose(cubic @ load, distributed[1] * length**4 / 4, rtol=REL)
    axial = uniform_load(length, distributed * np.array([[1.0], [0.0]]), False)
    np.testing.assert_allclose(axial[0] + axial[2], distributed[0] * length, rtol=REL)
    np.testing.assert_array_equal(axial[[1, 3]], 0.0)


@pytest.mark.parametrize("length", LENGTHS)
@pytest.mark.parametrize("released", ((2,), (5,)))
def test_single_rotational_release_matches_closed_form_stiffness_and_loads(length, released):
    original = frame_stiffness(length, EA, EI)
    condensation = condense(original, released)
    expected = np.zeros((6, 6))
    expected[np.ix_([0, 3], [0, 3])] = EA / length * np.array([[1.0, -1.0], [-1.0, 1.0]])
    if released == (5,):
        indices = [1, 2, 4]
        reduced_bending = np.array(
            [[1.0, length, -1.0], [length, length**2, -length], [-1.0, -length, 1.0]]
        )
    else:
        indices = [1, 4, 5]
        reduced_bending = np.array(
            [[1.0, -1.0, length], [-1.0, 1.0, -length], [length, -length, length**2]]
        )
    expected[np.ix_(indices, indices)] = 3 * EI / length**3 * reduced_bending
    np.testing.assert_allclose(condensation.stiffness, expected, rtol=REL, atol=ACTION_ABS)
    distributed = np.array([[37.0, -21.0], [-80.0, 17.0]])
    original_load = uniform_load(length, distributed, True)
    qx, qy = distributed
    if released == (5,):
        expected_load = np.vstack(
            [
                qx * length / 2,
                5 * qy * length / 8,
                qy * length**2 / 8,
                qx * length / 2,
                3 * qy * length / 8,
                np.zeros(2),
            ]
        )
    else:
        expected_load = np.vstack(
            [
                qx * length / 2,
                3 * qy * length / 8,
                np.zeros(2),
                qx * length / 2,
                5 * qy * length / 8,
                -qy * length**2 / 8,
            ]
        )
    np.testing.assert_allclose(
        condensation.loads(original_load), expected_load, rtol=REL, atol=ACTION_ABS
    )
    displacement = np.zeros((6, 2))
    displacement[3] = [0.003, -0.002]
    displacement[4] = [0.001, -0.003]
    recovered = condensation.recover(displacement, original_load)
    end_actions = original @ recovered - original_load
    np.testing.assert_allclose(end_actions[list(released)], 0.0, rtol=0.0, atol=ACTION_ABS)
    np.testing.assert_allclose(
        end_actions, expected @ displacement - expected_load, rtol=REL, atol=ACTION_ABS
    )


@pytest.mark.parametrize("length", LENGTHS)
def test_two_rotational_releases_preserve_shear_loads_and_recover_free_end_slopes(length):
    original = frame_stiffness(length, EA, EI)
    condensation = condense(original, (2, 5))
    np.testing.assert_array_equal(condensation.stiffness[[1, 2, 4, 5]], 0.0)
    distributed = np.array([[0.0], [-80.0]])
    load = uniform_load(length, distributed, True)
    expected_load = np.array([[0.0], [-40.0 * length], [0.0], [0.0], [-40.0 * length], [0.0]])
    np.testing.assert_allclose(condensation.loads(load), expected_load, rtol=REL)
    recovered = condensation.recover(np.zeros((6, 1)), load)
    expected_slopes = np.array([-80.0 * length**3 / (24 * EI), 80.0 * length**3 / (24 * EI)])
    np.testing.assert_allclose(recovered[[2, 5], 0], expected_slopes, rtol=REL)
    np.testing.assert_allclose((original @ recovered - load)[[2, 5]], 0.0, atol=ACTION_ABS)


@pytest.mark.parametrize("element_count", (1, 2, 4, 8))
def test_prismatic_cantilever_uniform_load_mesh_invariance_at_nodes_and_member_stations(
    element_count,
):
    length, qy = 3.0, -500.0
    value = beam_model(force=(0.0, 0.0, 0.0))
    value["nodes"] = [
        {"id": f"node:{i}", "coordinates": [length * i / element_count, 0.0, 0.0]}
        for i in range(element_count + 1)
    ]
    value["supports"][0]["node_id"] = "node:0"
    value["elements"] = [
        {
            "id": f"member:{i}",
            "kind": "frame2d",
            "node_ids": [f"node:{i}", f"node:{i + 1}"],
            "section_id": "sec:beam",
        }
        for i in range(element_count)
    ]
    value["loads"] = [
        {
            "id": f"load:{i}",
            "kind": "uniform_frame",
            "pattern_id": "pattern:1",
            "target_id": f"member:{i}",
            "coordinate_system": "local",
            "value": [0.0, qy, 0.0],
        }
        for i in range(element_count)
    ]
    model = compile_input(value)
    result = solve(model)
    # Shorter elements increase the global stiffness condition; allow 3e-10 rel.
    for i in range(element_count + 1):
        x = length * i / element_count
        exact_v = qy * x**2 * (6 * length**2 - 4 * length * x + x**2) / (24 * E * IZ)
        exact_theta = qy * x * (3 * length**2 - 3 * length * x + x**2) / (6 * E * IZ)
        assert result.displacements[index(model, f"node:{i}", "UY"), 0] == pytest.approx(
            exact_v, rel=3e-10, abs=1e-13
        )
        assert result.displacements[index(model, f"node:{i}", "RZ"), 0] == pytest.approx(
            exact_theta, rel=3e-10, abs=1e-13
        )
    for i in range(element_count):
        for station in sample_element(result.elements[f"member:{i}"], 0, (0.0, 0.5, 1.0)):
            x = length * i / element_count + station.x
            exact_v = qy * x**2 * (6 * length**2 - 4 * length * x + x**2) / (24 * E * IZ)
            assert station.transverse_displacement == pytest.approx(exact_v, rel=3e-10, abs=1e-13)
            assert station.bending_moment == pytest.approx(
                qy * (length - x) ** 2 / 2, rel=3e-10, abs=1e-7
            )
    assert result.reactions[index(model, "node:0", "UY"), 0] == pytest.approx(
        -qy * length, rel=3e-10
    )
    assert result.reactions[index(model, "node:0", "RZ"), 0] == pytest.approx(
        -qy * length**2 / 2, rel=3e-10
    )
