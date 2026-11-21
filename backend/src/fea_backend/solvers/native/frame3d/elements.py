"""Spatial beam mathematics extracted from selfcode's beam_element_new/tim.

SI; local order (ux,uy,uz,rx,ry,rz) at I then J; x=I->J. The compiled
right-handed axes have global-to-local ROWS. Iy bends uz; Iz bends uy.
Timoshenko shear areas, when explicitly supplied, are (Ay, Az), resisting
local y and z shear respectively. No guessed section factors are used.
"""

import numpy as np

from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array, Condensation


def stiffness(
    length: float,
    E: float,
    G: float,
    A: float,
    Iy: float,
    Iz: float,
    J: float,
    *,
    shear_areas: tuple[float, float] | None = None,
) -> Array:
    if shear_areas is not None and len(shear_areas) != 2:
        raise BackendError("INPUT_INVALID", "Timoshenko requires explicit local Ay and Az")
    values = (length, E, G, A, Iy, Iz, J, *(shear_areas or ()))
    if not np.isfinite(values).all() or min(values) <= 0:
        raise BackendError(
            "INPUT_INVALID", "Beam dimensions and rigidities must be positive finite"
        )
    L = length
    result = np.zeros((12, 12), dtype=np.float64)
    pair = np.array([[1.0, -1.0], [-1.0, 1.0]])
    result[np.ix_([0, 6], [0, 6])] = E * A / L * pair
    result[np.ix_([3, 9], [3, 9])] = G * J / L * pair
    for slots, inertia, shear_area, sign in (
        ([1, 5, 7, 11], Iz, None if shear_areas is None else shear_areas[0], 1),
        ([2, 4, 8, 10], Iy, None if shear_areas is None else shear_areas[1], -1),
    ):
        phi = 0.0 if shear_area is None else 12 * E * inertia / (G * shear_area * L**2)
        block = (
            E
            * inertia
            / (L**3 * (1 + phi))
            * np.array(
                [
                    [12, 6 * L, -12, 6 * L],
                    [6 * L, (4 + phi) * L**2, -6 * L, (2 - phi) * L**2],
                    [-12, -6 * L, 12, -6 * L],
                    [6 * L, (2 - phi) * L**2, -6 * L, (4 + phi) * L**2],
                ]
            )
        )
        signs = np.array([1, sign, 1, sign])
        result[np.ix_(slots, slots)] = block * signs[:, None] * signs[None, :]
    if not np.isfinite(result).all():
        raise BackendError("NONFINITE_RESULT", "Non-finite spatial element stiffness")
    return result


def transformation(axes: Array) -> Array:
    if (
        axes.shape != (3, 3)
        or not np.isfinite(axes).all()
        or not np.allclose(axes @ axes.T, np.eye(3), rtol=0, atol=2e-12)
        or not np.isclose(np.linalg.det(axes), 1.0, rtol=0, atol=2e-12)
    ):
        raise BackendError(
            "AXIS_MAPPING_FAILED", "Spatial axes must be orthonormal and right handed"
        )
    return np.asarray(np.kron(np.eye(4), axes), dtype=np.float64)


def uniform_load(length: float, q: Array) -> Array:
    """Exact consistent full-span force density (local x/y/z by case)."""
    if q.ndim != 2 or q.shape[0] != 3 or not np.isfinite(q).all():
        raise BackendError("INPUT_INVALID", "Invalid spatial distributed load")
    f = np.zeros((12, q.shape[1]), dtype=np.float64)
    f[:3] = f[6:9] = q * length / 2
    f[5] = q[1] * length**2 / 12
    f[11] = -f[5]
    f[4] = -q[2] * length**2 / 12
    f[10] = -f[4]
    return f


def condense(original: Array, released: tuple[int, ...]) -> Condensation:
    if (
        len(set(released)) != len(released)
        or set(released) - {3, 4, 5, 9, 10, 11}
        or {3, 9} <= set(released)
    ):
        raise BackendError("UNSUPPORTED_FEATURE", "Invalid spatial rotational releases")
    retained = tuple(i for i in range(12) if i not in released)
    result = original.copy()
    if released:
        a, r = list(retained), list(released)
        result[:] = 0
        try:
            result[np.ix_(a, a)] = original[np.ix_(a, a)] - original[np.ix_(a, r)] @ (
                np.linalg.solve(original[np.ix_(r, r)], original[np.ix_(r, a)])
            )
        except np.linalg.LinAlgError as exc:
            raise BackendError("NUMERICAL_INSTABILITY", "Singular released spatial block") from exc
        # Exact Schur identities, avoiding roundoff stiffness in doubly hinged planes.
        for pair, slots in (
            ({4, 10}, [2, 4, 8, 10]),
            ({5, 11}, [1, 5, 7, 11]),
            ({3}, [3, 9]),
            ({9}, [3, 9]),
        ):
            if pair <= set(released):
                result[slots, :] = 0
                result[:, slots] = 0
    return Condensation(original, result, retained, released)


def sample(
    length: float,
    rigidities: tuple[float, float, float],
    d: Array,
    actions: Array,
    q: Array,
    x: float,
) -> tuple[Array, Array, Array]:
    """EB exact field: Hermite displacement plus full-span UDL particular solution.

    d includes recovered internal rotations at hinges, rather than joint rotations.
    Section forces/moments are traction on the positive local-x cut face.
    """
    L, t = length, x / length
    EA, EIy, EIz = rigidities
    h = np.array(
        [
            1 - 3 * t * t + 2 * t**3,
            L * (t - 2 * t * t + t**3),
            3 * t * t - 2 * t**3,
            L * (-t * t + t**3),
        ]
    )
    translation = np.array(
        [
            (1 - t) * d[0] + t * d[6] + q[0] * x * (L - x) / (2 * EA),
            h @ d[[1, 5, 7, 11]] + q[1] * x * x * (L - x) ** 2 / (24 * EIz),
            h @ (d[[2, 4, 8, 10]] * [1, -1, 1, -1]) + q[2] * x * x * (L - x) ** 2 / (24 * EIy),
        ]
    )
    force = -actions[:3] - q * x
    moment = -actions[3:6] + np.cross([x, 0, 0], actions[:3] + q * x / 2)
    if not all(np.isfinite(v).all() for v in (translation, force, moment)):
        raise BackendError("NONFINITE_RESULT", "Non-finite spatial member recovery")
    return translation, force, moment
