"""CST membrane and flat Q4/MITC4 with covariant natural shear tying."""

import numpy as np

from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array
from fea_backend.solvers.native.shell.elements import ShellElement
from fea_backend.solvers.native.shell.elements import shape as q4_shape


def quadrature(nodes: int) -> tuple[tuple[float, float, float], ...]:
    if nodes == 3:
        return ((1 / 3, 1 / 3, 0.5),)
    g = float(1 / np.sqrt(3))
    return tuple((x, y, 1.0) for x, y in ((-g, -g), (g, -g), (g, g), (-g, g)))


def shape(nodes: int, x: float, y: float) -> tuple[Array, Array]:
    if nodes == 3:
        return np.array([1 - x - y, x, y]), np.array([[-1.0, -1.0], [1.0, 0.0], [0.0, 1.0]])
    return q4_shape(x, y)


def operators(
    local: Array, behavior: str, x: float, y: float
) -> tuple[Array, Array, Array, Array, float]:
    nodes = len(local)
    N, parent = shape(nodes, x, y)
    J = parent.T @ local
    determinant = float(np.linalg.det(J))
    if determinant <= 0 or not np.isfinite(determinant):
        raise BackendError("SHELL_GEOMETRY_INVALID", "Nonpositive planar surface Jacobian")
    gradient = np.linalg.solve(J, parent.T).T
    m, k, s = np.zeros((3, 6 * nodes)), np.zeros((3, 6 * nodes)), np.zeros((2, 6 * nodes))
    for i, (dx, dy) in enumerate(gradient):
        j = 6 * i
        m[:, j : j + 2] = [[dx, 0], [0, dy], [dy, dx]]
        if behavior == "Shell-Thick":
            k[:, j + 3 : j + 5] = [[0, dx], [-dy, 0], [-dx, dy]]
    if behavior == "Shell-Thick":
        covariant = np.zeros_like(s)
        for component, ties in (
            (0, ((0.0, -1.0, (1 - y) / 2), (0.0, 1.0, (1 + y) / 2))),
            (1, ((-1.0, 0.0, (1 - x) / 2), (1.0, 0.0, (1 + x) / 2))),
        ):
            for tx, ty, weight in ties:
                Nt, dt = shape(nodes, tx, ty)
                tangent = (dt.T @ local)[component]
                covariant[component, 2::6] += weight * dt[:, component]
                covariant[component, 3::6] -= weight * tangent[1] * Nt
                covariant[component, 4::6] += weight * tangent[0] * Nt
        s = np.linalg.solve(J, covariant)
    return N, m, k, s, determinant


def build(local: Array, t: float, E: float, nu: float, behavior: str) -> ShellElement:
    if (
        behavior not in {"Membrane", "Shell-Thick"}
        or len(local) not in (3, 4)
        or len(local) == 3
        and behavior != "Membrane"
    ):
        raise BackendError(
            "UNSUPPORTED_FEATURE", "Only CST membrane and Q4 membrane/MITC4 verified"
        )
    if not np.isfinite([t, E, nu]).all() or min(t, E) <= 0 or not -1 < nu < 0.49:
        raise BackendError("SHELL_PARAMETERS_UNSUPPORTED", "Invalid planar isotropic properties")
    D = E / (1 - nu**2) * np.array([[1, nu, 0], [nu, 1, 0], [0, 0, (1 - nu) / 2]])
    A = t * D
    B = t**3 / 12 * D if behavior == "Shell-Thick" else np.zeros((3, 3))
    S = 5 * E * t / (12 * (1 + nu)) * np.eye(2) if behavior == "Shell-Thick" else np.zeros((2, 2))
    K = np.zeros((6 * len(local), 6 * len(local)))
    for x, y, w in quadrature(len(local)):
        _, m, k, s, measure = operators(local, behavior, x, y)
        K += (m.T @ A @ m + k.T @ B @ k + s.T @ S @ s) * measure * w
    if not np.isfinite(K).all():
        raise BackendError("NONFINITE_RESULT", "Nonfinite isoparametric surface stiffness")
    return ShellElement(
        float(np.ptp(local[:, 0])),
        float(np.ptp(local[:, 1])),
        t,
        A,
        B,
        S,
        (K + K.T) / 2,
        behavior,
        None,
        local.copy(),
    )
    if local.shape != (len(local), 2) or not np.isfinite(local).all():
        raise BackendError("SHELL_GEOMETRY_INVALID", "Invalid finite planar coordinates")
    if len(local) == 4:
        for x, y in ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)):
            operators(local, behavior, x, y)


def uniform_load(data: ShellElement, traction: Array) -> Array:
    assert data.local_coordinates is not None
    result = np.zeros((len(data.local_coordinates) * 6, traction.shape[1]))
    for x, y, w in quadrature(len(data.local_coordinates)):
        N, _, _, _, measure = operators(data.local_coordinates, data.behavior, x, y)
        for i, Ni in enumerate(N):
            result[6 * i : 6 * i + 3] += Ni * traction * measure * w
    return result
