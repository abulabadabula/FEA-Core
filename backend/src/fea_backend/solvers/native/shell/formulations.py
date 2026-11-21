"""Distinct Q4 membrane and nonconforming rectangular Kirchhoff-Adini elements.

The thin polynomial is solved from nodal w, rx=w,y and ry=-w,x. It has no
independent shear strain. Equilibrium shear div(M) is a recovered field only.
"""

import math

import numpy as np

from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array
from fea_backend.solvers.native.shell import elements as mitc
from fea_backend.solvers.native.shell import isoparametric

POWERS = (
    (0, 0),
    (1, 0),
    (0, 1),
    (2, 0),
    (1, 1),
    (0, 2),
    (3, 0),
    (2, 1),
    (1, 2),
    (0, 3),
    (3, 1),
    (1, 3),
)
THIN = {"Plate-Thin", "Shell-Thin"}


def polynomial(x: float, y: float, dx: int = 0, dy: int = 0) -> Array:
    return np.array(
        [
            math.factorial(i)
            / math.factorial(i - dx)
            * math.factorial(j)
            / math.factorial(j - dy)
            * x ** (i - dx)
            * y ** (j - dy)
            if i >= dx and j >= dy
            else 0.0
            for i, j in POWERS
        ]
    )


def quadrature(behavior: str) -> tuple[tuple[float, float, float], ...]:
    if behavior not in THIN:
        return tuple((float(x), float(y), 1.0) for x, y in mitc.GAUSS)
    points, weights = np.polynomial.legendre.leggauss(3)
    return tuple(
        (float(x), float(y), float(wx * wy))
        for x, wx in zip(points, weights, strict=True)
        for y, wy in zip(points, weights, strict=True)
    )


def thin_coefficients(a: float, b: float) -> Array:
    V = np.vstack(
        [
            row
            for x, y in ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))
            for row in (polynomial(x, y), polynomial(x, y, dy=1), polynomial(x, y, dx=1))
        ]
    )
    mapping = np.zeros((12, 24))
    for i in range(4):
        mapping[3 * i, 6 * i + 2] = 1
        mapping[3 * i + 1, 6 * i + 3] = b / 2
        mapping[3 * i + 2, 6 * i + 4] = -a / 2
    return np.asarray(np.linalg.solve(V, mapping))


def operators(data: mitc.ShellElement, x: float, y: float) -> tuple[Array, ...]:
    if data.local_coordinates is not None:
        return isoparametric.operators(data.local_coordinates, data.behavior, x, y)[:4]
    N, m, k, s = mitc.operators(data.a, data.b, x, y)
    if data.behavior == "Membrane":
        return N, m, np.zeros_like(k), np.zeros_like(s)
    if data.behavior not in THIN:
        return N, m, k, s
    assert data.coefficients is not None
    k = (
        -np.vstack(
            (
                polynomial(x, y, 2, 0) * (2 / data.a) ** 2,
                polynomial(x, y, 0, 2) * (2 / data.b) ** 2,
                polynomial(x, y, 1, 1) * 8 / (data.a * data.b),
            )
        )
        @ data.coefficients
    )
    return N, m if data.behavior == "Shell-Thin" else np.zeros_like(m), k, np.zeros_like(s)


def shear_recovery(data: mitc.ShellElement, x: float, y: float) -> Array:
    if data.behavior not in THIN:
        return data.shear @ operators(data, x, y)[3]
    assert data.coefficients is not None
    dxxx = polynomial(x, y, 3, 0) * (2 / data.a) ** 3
    dxxy = polynomial(x, y, 2, 1) * (2 / data.a) ** 2 * 2 / data.b
    dxyy = polynomial(x, y, 1, 2) * 2 / data.a * (2 / data.b) ** 2
    dyyy = polynomial(x, y, 0, 3) * (2 / data.b) ** 3
    B = data.bending
    return (
        -np.vstack(
            (
                B[0, 0] * dxxx + (B[0, 1] + 2 * B[2, 2]) * dxyy,
                B[1, 1] * dyyy + (B[1, 0] + 2 * B[2, 2]) * dxxy,
            )
        )
        @ data.coefficients
    )


def build(
    a: float, b: float, t: float, E: float, nu: float, behavior: str = "Shell-Thick"
) -> mitc.ShellElement:
    if behavior == "Shell-Thick":
        return mitc.build(a, b, t, E, nu)
    if behavior not in {"Membrane", *THIN}:
        raise BackendError("UNSUPPORTED_FEATURE", "Unverified rectangular surface formulation")
    if not np.isfinite([a, b, t, E, nu]).all() or min(a, b, t, E) <= 0 or not -1 < nu < 0.49:
        raise BackendError("SHELL_PARAMETERS_UNSUPPORTED", "Invalid isotropic surface properties")
    D = E / (1 - nu**2) * np.array([[1, nu, 0], [nu, 1, 0], [0, 0, (1 - nu) / 2]])
    A = t * D if behavior != "Plate-Thin" else np.zeros((3, 3))
    B = t**3 / 12 * D if behavior in THIN else np.zeros((3, 3))
    K = np.zeros((24, 24))
    data = mitc.ShellElement(
        a,
        b,
        t,
        A,
        B,
        np.zeros((2, 2)),
        K,
        behavior,
        thin_coefficients(a, b) if behavior in THIN else None,
    )
    for x, y, weight in quadrature(behavior):
        _, m, k, _ = operators(data, x, y)
        K += (m.T @ A @ m + k.T @ B @ k) * a * b / 4 * weight
    if not np.isfinite(K).all():
        raise BackendError("NONFINITE_RESULT", "Non-finite rectangular surface stiffness")
    return data


def uniform_load(data: mitc.ShellElement, traction: Array) -> Array:
    unsupported = (
        traction[2:3]
        if data.behavior == "Membrane"
        else (traction[:2] if data.behavior == "Plate-Thin" else np.zeros((0, traction.shape[1])))
    )
    if np.max(np.abs(unsupported), initial=0) > 1e-12 * max(
        float(np.max(np.abs(traction), initial=0)), 1e-300
    ):
        raise BackendError(
            "SURFACE_LOAD_UNSUPPORTED", "Surface load exceeds behavior displacement space"
        )
    if data.local_coordinates is not None:
        return isoparametric.uniform_load(data, traction)
    if data.behavior not in THIN:
        return mitc.uniform_load(data.a * data.b, traction)
    result = np.zeros((24, traction.shape[1]))
    assert data.coefficients is not None
    for x, y, weight in quadrature(data.behavior):
        N = mitc.shape(x, y)[0]
        U = np.zeros((3, 24))
        if data.behavior == "Shell-Thin":
            U[0, 0::6] = N
            U[1, 1::6] = N
        U[2] = polynomial(x, y) @ data.coefficients
        result += U.T @ traction * data.a * data.b / 4 * weight
    return result


def samples(data: mitc.ShellElement) -> tuple[tuple[float, float, float], ...]:
    return (
        isoparametric.quadrature(len(data.local_coordinates))
        if data.local_coordinates is not None
        else quadrature(data.behavior)
    )


def integration_measure(data: mitc.ShellElement, x: float, y: float, weight: float) -> float:
    if data.local_coordinates is not None:
        return isoparametric.operators(data.local_coordinates, data.behavior, x, y)[4] * weight
    return data.a * data.b / 4 * weight
