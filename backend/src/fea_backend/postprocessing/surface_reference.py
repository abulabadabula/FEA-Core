"""Independent closed-form Adini shapes and rectangular surface quadrature.

No numerical-element imports or polynomial interpolation solves. The explicit
vertex functions are differentiated as products of one-variable polynomials.
"""

from functools import lru_cache
from typing import Any

import numpy as np
from numpy.polynomial.polynomial import polyder, polymul, polyval

THIN = {"kirchhoff_adini", "q4_adini"}


def quadrature(formulation: str) -> tuple[tuple[float, float, float], ...]:
    if formulation == "cst_membrane":
        return ((1 / 3, 1 / 3, 0.5),)
    if formulation in THIN:
        g = float(np.sqrt(3 / 5))
        rule = ((-g, 5 / 9), (0.0, 8 / 9), (g, 5 / 9))
        return tuple((x, y, wx * wy) for x, wx in rule for y, wy in rule)
    g = float(1 / np.sqrt(3))
    return tuple((x, y, 1.0) for x, y in ((-g, -g), (g, -g), (g, g), (-g, g)))


@lru_cache(maxsize=4096)
def adini(a: float, b: float, x: float, y: float, dx: int = 0, dy: int = 0) -> Any:
    result = np.zeros(24)

    def product(px: Any, py: Any) -> float:
        return float(polyval(x, polyder(px, dx)) * polyval(y, polyder(py, dy)))

    for i, (sx, sy) in enumerate(((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))):
        px, py = [1.0, sx], [1.0, sy]
        # w_i=(1+sx*x)(1+sy*y)(2+sx*x+sy*y-x*x-y*y)/8.
        result[6 * i + 2] = (
            product(polymul(px, [2.0, sx, -1.0]), py) + product(px, polymul(py, [0.0, sy, -1.0]))
        ) / 8
        result[6 * i + 3] = b * sy / 16 * product(px, polymul(py, [-1.0, 0.0, 1.0]))
        result[6 * i + 4] = -a * sx / 16 * product(polymul(px, [-1.0, 0.0, 1.0]), py)
    result *= (2 / a) ** dx * (2 / b) ** dy
    result.flags.writeable = False
    return result


def curvature(a: float, b: float, x: float, y: float) -> Any:
    return -np.vstack(
        (adini(a, b, x, y, 2, 0), adini(a, b, x, y, 0, 2), 2 * adini(a, b, x, y, 1, 1))
    )


def equilibrium_shear(B: Any, a: float, b: float, x: float, y: float) -> Any:
    kx = -np.vstack((adini(a, b, x, y, 3, 0), adini(a, b, x, y, 1, 2), 2 * adini(a, b, x, y, 2, 1)))
    ky = -np.vstack((adini(a, b, x, y, 2, 1), adini(a, b, x, y, 0, 3), 2 * adini(a, b, x, y, 1, 2)))
    return np.vstack((B[0] @ kx + B[2] @ ky, B[2] @ kx + B[1] @ ky))


def uniform_load(formulation: str, a: float, b: float, traction: Any) -> Any:
    result = np.zeros(24)
    for x, y, weight in quadrature(formulation):
        n = np.array(
            [(1 + sx * x) * (1 + sy * y) / 4 for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        )
        if formulation != "kirchhoff_adini":
            result[0::6] += n * traction[0] * a * b / 4 * weight
            result[1::6] += n * traction[1] * a * b / 4 * weight
        if formulation in THIN:
            result += adini(a, b, x, y) * traction[2] * a * b / 4 * weight
        elif formulation != "q4_membrane":
            result[2::6] += n * traction[2] * a * b / 4 * weight
    return result
