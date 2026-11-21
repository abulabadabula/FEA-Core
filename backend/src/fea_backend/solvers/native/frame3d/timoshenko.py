"""Exact constant-section Timoshenko equilibrium fields, including uniform loading."""

import numpy as np

from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array


def sample(
    length: float,
    rigidities: tuple[float, float, float],
    shear: tuple[float, float],
    d: Array,
    actions: Array,
    q: Array,
    x: float,
) -> tuple[Array, Array, Array]:
    EA, EIy, EIz = rigidities
    GAy, GAz = shear
    force = -actions[:3] - q * x
    moment = -actions[3:6] + np.cross([x, 0, 0], actions[:3] + q * x / 2)
    translation = np.array(
        [
            d[0] - actions[0] * x / EA - q[0] * x * x / (2 * EA),
            d[1]
            + d[5] * x
            - actions[5] * x * x / (2 * EIz)
            + actions[1] * x**3 / (6 * EIz)
            + q[1] * x**4 / (24 * EIz)
            - (actions[1] * x + q[1] * x * x / 2) / GAy,
            d[2]
            - d[4] * x
            + actions[4] * x * x / (2 * EIy)
            + actions[2] * x**3 / (6 * EIy)
            + q[2] * x**4 / (24 * EIy)
            - (actions[2] * x + q[2] * x * x / 2) / GAz,
        ]
    )
    if not all(np.isfinite(v).all() for v in (translation, force, moment)):
        raise BackendError("NONFINITE_RESULT", "Nonfinite Timoshenko recovery")
    return translation, force, moment
