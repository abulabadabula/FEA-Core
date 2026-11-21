"""Independent explicit barycentric/Q4 map and covariant MITC4 reconstruction."""

from typing import Any

import numpy as np

from fea_backend.errors import BackendError
from fea_backend.postprocessing.surface_reference import quadrature


def operators(local: Any, formulation: str, x: float, y: float) -> tuple[Any, ...]:
    count = len(local)
    if count == 3:
        N = np.array([1 - x - y, x, y])
        r, s = np.array([-1.0, 1.0, 0.0]), np.array([-1.0, 0.0, 1.0])
    else:
        N = (
            np.array([(1 - x) * (1 - y), (1 + x) * (1 - y), (1 + x) * (1 + y), (1 - x) * (1 + y)])
            / 4
        )
        r = np.array([y - 1, 1 - y, 1 + y, -1 - y]) / 4
        s = np.array([x - 1, -1 - x, 1 + x, 1 - x]) / 4
    xr, yr = float(r @ local[:, 0]), float(r @ local[:, 1])
    xs, ys = float(s @ local[:, 0]), float(s @ local[:, 1])
    det = xr * ys - yr * xs
    if det <= 0 or not np.isfinite(det):
        raise BackendError("RESULT_MAPPING_INVALID", "Nonpositive independent surface map")
    dx, dy = (ys * r - yr * s) / det, (xr * s - xs * r) / det
    m, k, shear = np.zeros((3, 6 * count)), np.zeros((3, 6 * count)), np.zeros((2, 6 * count))
    m[0, 0::6], m[1, 1::6] = dx, dy
    m[2, 0::6], m[2, 1::6] = dy, dx
    if formulation == "mindlin_mitc4":
        k[0, 4::6], k[1, 3::6] = dx, -dy
        k[2, 3::6], k[2, 4::6] = -dx, dy
        c0, c1 = np.zeros(6 * count), np.zeros(6 * count)
        # Edge tangents and midpoint nodal averages, explicit on each ordered edge.
        for component, i, j, weight in (
            (0, 0, 1, (1 - y) / 2),
            (0, 3, 2, (1 + y) / 2),
            (1, 0, 3, (1 - x) / 2),
            (1, 1, 2, (1 + x) / 2),
        ):
            row = c0 if component == 0 else c1
            tangent = (local[j] - local[i]) / 2
            row[6 * i + 2] -= weight / 2
            row[6 * j + 2] += weight / 2
            for node in (i, j):
                row[6 * node + 3] -= weight * tangent[1] / 2
                row[6 * node + 4] += weight * tangent[0] / 2
        shear[0] = (ys * c0 - yr * c1) / det
        shear[1] = (xr * c1 - xs * c0) / det
    return N, m, k, shear, det


def uniform_load(local: Any, formulation: str, traction: Any) -> Any:
    result = np.zeros(6 * len(local))
    for x, y, w in quadrature(formulation):
        N, _, _, _, det = operators(local, formulation, x, y)
        for i, Ni in enumerate(N):
            result[
                6 * i : 6 * i + (2 if formulation in {"q4_membrane", "cst_membrane"} else 3)
            ] += (
                (traction[:2] if formulation in {"q4_membrane", "cst_membrane"} else traction)
                * Ni
                * det
                * w
            )
    return result
