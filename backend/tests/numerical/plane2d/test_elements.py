import numpy as np
import pytest

from fea_backend.errors import BackendError
from fea_backend.solvers.native.plane_elements import build_plane, constitutive

GEOMETRIES = (
    ((0, 0), (2, 0), (0.2, 1.1)),
    ((0, 0), (2, 0.1), (1.6, 1.3), (-0.1, 0.9)),
)


@pytest.mark.parametrize("xy", GEOMETRIES)
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_affine_patch_rigid_motion_rank_and_energy(xy, mode):
    xy = np.array(xy, dtype=float)
    plane = build_plane(xy, 210e9, 0.27, 0.12, mode)
    # Independently prescribed affine displacement; engineering gamma=du/dy+dv/dx.
    u = np.column_stack(
        (0.002 * xy[:, 0] + 0.003 * xy[:, 1], -0.001 * xy[:, 0] + 0.004 * xy[:, 1])
    ).ravel()
    expected = np.array([0.002, 0.004, 0.002])
    for ip in plane.points:
        np.testing.assert_allclose(ip.B @ u, expected, rtol=2e-13, atol=1e-17)
        for rigid in (
            np.tile([1.0, 0.0], len(xy)),
            np.tile([0.0, 1.0], len(xy)),
            np.column_stack((-xy[:, 1], xy[:, 0])).ravel(),
        ):
            np.testing.assert_allclose(ip.B @ rigid, 0, atol=1e-14)
    np.testing.assert_allclose(plane.stiffness, plane.stiffness.T, rtol=2e-14, atol=2e-5)
    eigen = np.linalg.eigvalsh(plane.stiffness)
    assert np.count_nonzero(np.abs(eigen) < eigen[-1] * 1e-12) == 3
    assert eigen[3] > 0  # Q4 full integration has no hourglass zero modes.
    volume = sum(ip.measure for ip in plane.points)
    assert 0.5 * u @ plane.stiffness @ u == pytest.approx(
        0.5 * volume * expected @ plane.D @ expected, rel=2e-13
    )


@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_cst_stiffness_against_independent_unit_triangle_matrix(mode):
    p = build_plane(np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]), 12.0, 0.25, 2.0, mode)
    # Unit right triangle B is an exact integer matrix, independently specified.
    B = np.array([[-1, 0, 1, 0, 0, 0], [0, -1, 0, 0, 0, 1], [-1, -1, 0, 1, 1, 0]])
    D = (
        np.array([[12.8, 3.2, 0], [3.2, 12.8, 0], [0, 0, 4.8]])
        if mode == "plane-stress"
        else np.array([[14.4, 4.8, 0], [4.8, 14.4, 0], [0, 0, 4.8]])
    )
    np.testing.assert_allclose(p.stiffness, B.T @ D @ B, rtol=1e-14, atol=1e-14)


@pytest.mark.parametrize("xy", GEOMETRIES)
def test_thickness_modulus_translation_and_consistent_load_scaling(xy):
    xy = np.array(xy, dtype=float)
    p = build_plane(xy, 200e9, 0.3, 0.2, "plane-stress")
    thicker = build_plane(xy, 200e9, 0.3, 0.6, "plane-stress")
    stiffer = build_plane(xy + 1000.0, 600e9, 0.3, 0.2, "plane-stress")
    np.testing.assert_allclose(thicker.stiffness, 3 * p.stiffness, rtol=2e-13, atol=3e-4)
    np.testing.assert_allclose(stiffer.stiffness, 3 * p.stiffness, rtol=2e-10, atol=0.01)
    # Polygon shoelace area is independent of quadrature implementation.
    cross = [
        xy[i, 0] * xy[(i + 1) % len(xy), 1] - xy[(i + 1) % len(xy), 0] * xy[i, 1]
        for i in range(len(xy))
    ]
    area = sum(cross) / 2
    centroid = sum((xy[i] + xy[(i + 1) % len(xy)]) * cross[i] for i in range(len(xy))) / (6 * area)
    b = np.array([13.0, -29.0])
    load = p.body_load(b).reshape(-1, 2)
    np.testing.assert_allclose(load.sum(axis=0), b * area * 0.2, rtol=2e-14)
    moment = sum(xy[:, 0] * load[:, 1] - xy[:, 1] * load[:, 0])
    assert moment == pytest.approx(
        (centroid[0] * b[1] - centroid[1] * b[0]) * area * 0.2, rel=2e-14
    )
    for edge in range(len(xy)):
        length = np.linalg.norm(xy[(edge + 1) % len(xy)] - xy[edge])
        np.testing.assert_allclose(
            p.edge_load(edge, b).reshape(-1, 2).sum(axis=0), b * length * 0.2
        )


@pytest.mark.parametrize(
    "xy",
    [
        ((0, 0), (0, 1), (1, 0)),
        ((0, 0), (1, 0), (2, 0)),
        ((0, 0), (1, 1), (1, 0), (0, 1)),
        ((0, 0), (1, 0), (0.2, 0.2), (0, 1)),
        ((0, 0), (1, 0), (1, 1e-8), (0, 1e-8)),
    ],
)
def test_bad_orientation_degeneracy_concavity_and_distortion_rejected(xy):
    with pytest.raises(BackendError) as error:
        build_plane(np.array(xy, dtype=float), 1000.0, 0.3, 0.1, "plane-stress")
    assert error.value.code in {"INVALID_ELEMENT_JACOBIAN", "ELEMENT_DISTORTION"}


@pytest.mark.parametrize(
    "E,nu,t",
    [
        (0.0, 0.3, 0.1),
        (float("inf"), 0.3, 0.1),
        (1.0, 0.5, 0.1),
        (1.0, -1.0, 0.1),
        (1.0, 0.3, 0.0),
        (1.0, 0.3, float("nan")),
    ],
)
def test_invalid_material_and_thickness(E, nu, t):
    with pytest.raises(BackendError):
        build_plane(np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]), E, nu, t, "plane-stress")


def test_near_incompressible_plane_strain_is_not_silently_enabled():
    with pytest.raises(BackendError, match="locking"):
        constitutive(200e9, 0.4999, "plane-strain")
