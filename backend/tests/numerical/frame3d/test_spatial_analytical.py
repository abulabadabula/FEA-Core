"""Independent spatial closed forms, six DOFs, axes and non-square section checks."""

import math

import numpy as np
import pytest

from fea_backend.solvers.pynite_adapter.verification import benchmark_model
from tests.numerical.frame3d.helpers import run

E, G, A, IY, IZ, J, L = 200e9, 200e9 / 2.6, 0.01, 4e-6, 8e-6, 1e-5, 3.0


@pytest.mark.parametrize("direction", range(6))
def test_six_independent_tip_actions(direction):
    document = benchmark_model()
    load = np.zeros(6)
    load[direction] = 1000
    document["loads"][0].update(force=load[:3].tolist(), moment=load[3:].tolist())
    result = run(document)
    expected = np.zeros(6)
    if direction == 0:
        expected[0] = 1000 * L / (E * A)
    elif direction == 1:
        expected[1], expected[5] = 1000 * L**3 / (3 * E * IZ), 1000 * L**2 / (2 * E * IZ)
    elif direction == 2:
        expected[2], expected[4] = 1000 * L**3 / (3 * E * IY), -1000 * L**2 / (2 * E * IY)
    elif direction == 3:
        expected[3] = 1000 * L / (G * J)
    elif direction == 4:
        expected[2], expected[4] = -1000 * L**2 / (2 * E * IY), 1000 * L / (E * IY)
    else:
        expected[1], expected[5] = 1000 * L**2 / (2 * E * IZ), 1000 * L / (E * IZ)
    np.testing.assert_allclose(result.cases[0].displacements[6:], expected, rtol=2e-11, atol=1e-13)
    reaction = -load.copy()
    reaction[3:] -= np.cross([L, 0, 0], load[:3])
    np.testing.assert_allclose(result.cases[0].reactions[:6], reaction, rtol=2e-11, atol=1e-8)


@pytest.mark.parametrize(
    "axis,end,base_y,base_z",
    [
        ([1, 0, 0], [3, 0, 0], [0, 1, 0], [0, 0, 1]),
        ([-1, 0, 0], [-3, 0, 0], [0, 1, 0], [0, 0, -1]),
        ([0, 1, 0], [0, 3, 0], [1, 0, 0], [0, 0, -1]),
        ([0, -1, 0], [0, -3, 0], [1, 0, 0], [0, 0, 1]),
        ([0, 0, 1], [0, 0, 3], [0, 1, 0], [-1, 0, 0]),
        ([0, 0, -1], [0, 0, -3], [0, 1, 0], [1, 0, 0]),
        ([0.6, 0.8, 0], [1.8, 2.4, 0], [-0.8, 0.6, 0], [0, 0, 1]),
    ],
)
@pytest.mark.parametrize("angle", [0.0, math.pi / 6, -math.pi / 2])
def test_rotated_asymmetric_spatial_cantilever(axis, end, base_y, base_z, angle):
    document = benchmark_model()
    document["nodes"][1]["coordinates"] = end
    document["elements"][0]["rotation"] = angle
    force = np.array([123.0, -1000.0, 321.0])
    moment = np.array([90.0, -50.0, 80.0])
    document["loads"][0].update(force=force.tolist(), moment=moment.tolist())
    # Independently specified axes for each geometric direction, rotated in radians.
    y, z = np.asarray(base_y), np.asarray(base_z)
    c, s = math.cos(angle), math.sin(angle)
    r = np.array([axis, c * y + s * z, -s * y + c * z])
    fx, fy, fz = r @ force
    mx, my, mz = r @ moment
    u = [
        fx * L / (E * A),
        fy * L**3 / (3 * E * IZ) + mz * L**2 / (2 * E * IZ),
        fz * L**3 / (3 * E * IY) - my * L**2 / (2 * E * IY),
    ]
    theta = [
        mx * L / (G * J),
        -fz * L**2 / (2 * E * IY) + my * L / (E * IY),
        fy * L**2 / (2 * E * IZ) + mz * L / (E * IZ),
    ]
    result = run(document)
    np.testing.assert_allclose(result.cases[0].displacements[6:9], r.T @ u, rtol=2e-10, atol=1e-13)
    np.testing.assert_allclose(
        result.cases[0].displacements[9:12], r.T @ theta, rtol=2e-10, atol=1e-13
    )
    np.testing.assert_allclose(result.submembers[0].local_axes, r, rtol=0, atol=2e-12)
    sample = result.submembers[0].cases[0].samples[-1]
    np.testing.assert_allclose(sample.coordinates, end, rtol=0, atol=1e-13)
    np.testing.assert_allclose(sample.local_translation, u, rtol=2e-10, atol=1e-13)


@pytest.mark.parametrize("direction,inertia", [(1, IZ), (2, IY)])
def test_uniform_transverse_cantilever_exact_field(direction, inertia):
    document = benchmark_model()
    q = [0, 0, 0]
    q[direction] = -500
    document["loads"] = [
        dict(
            id="udl:1",
            kind="uniform_frame",
            pattern_id="pattern:1",
            target_id="member:1",
            coordinate_system="global",
            value=q,
        )
    ]
    result = run(document)
    samples = result.submembers[0].cases[0].samples
    for sample in samples:
        x = sample.station
        expected = -500 * x * x * (6 * L * L - 4 * L * x + x * x) / (24 * E * inertia)
        assert sample.local_translation[direction] == pytest.approx(expected, rel=2e-11, abs=1e-13)
    assert result.cases[0].reactions[direction] == pytest.approx(500 * L, abs=1e-8)


@pytest.mark.parametrize("radius", [0.02, 0.05, 0.1])
def test_circular_shaft_independent_polar_moment(radius):
    document = benchmark_model()
    document["sections"][0].update(
        A=math.pi * radius**2,
        Iy=math.pi * radius**4 / 4,
        Iz=math.pi * radius**4 / 4,
        J=math.pi * radius**4 / 2,
    )
    document["loads"][0].update(force=[0, 0, 0], moment=[500, 0, 0])
    result = run(document)
    assert result.cases[0].displacements[9] == pytest.approx(
        500 * L / (G * math.pi * radius**4 / 2), rel=2e-11
    )
    assert result.submembers[0].cases[0].samples[5].local_moment[0] == pytest.approx(-500, abs=1e-8)
