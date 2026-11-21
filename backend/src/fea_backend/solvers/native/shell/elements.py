"""Flat rectangular Q4 membrane + MITC4 Mindlin bending/shear, no drilling penalty.

Physical rotations: u(z)=u0+z*ry, v(z)=v0-z*rx; gamma=(w,x+ry,w,y-rx).
Local DOFs are six slots per node; rz has identically zero stiffness and is NOT
assigned to a shell-only production node. Geometry axes have global-to-local rows.
MITC4 ties covariant shear on opposite edge midpoints, then integrates 2x2.
"""

from dataclasses import dataclass

import numpy as np

from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array
from fea_backend.solvers.native.frame3d.elements import transformation as beam_transform

GAUSS = tuple((x / np.sqrt(3), y / np.sqrt(3)) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)))


def shape(xi: float, eta: float) -> tuple[Array, Array]:
    signs = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]], dtype=np.float64)
    N = (1 + signs[:, 0] * xi) * (1 + signs[:, 1] * eta) / 4
    derivative = (
        np.column_stack(
            (signs[:, 0] * (1 + signs[:, 1] * eta), signs[:, 1] * (1 + signs[:, 0] * xi))
        )
        / 4
    )
    return N, derivative


def operators(a: float, b: float, xi: float, eta: float) -> tuple[Array, Array, Array, Array]:
    N, parent = shape(xi, eta)
    gradient = parent * [2 / a, 2 / b]
    membrane, bending = np.zeros((3, 24)), np.zeros((3, 24))
    for i, (dx, dy) in enumerate(gradient):
        j = 6 * i
        membrane[:, j : j + 2] = [[dx, 0], [0, dy], [dy, dx]]
        bending[:, j + 3 : j + 5] = [[0, dx], [-dy, 0], [-dx, dy]]
    shear = np.zeros((2, 24))
    for component, ties in (
        (0, ((0.0, -1.0, (1 - eta) / 2), (0.0, 1.0, (1 + eta) / 2))),
        (1, ((-1.0, 0.0, (1 - xi) / 2), (1.0, 0.0, (1 + xi) / 2))),
    ):
        for tx, ty, weight in ties:
            Nt, dt = shape(tx, ty)
            for i in range(4):
                j = 6 * i
                shear[component, j + 2] += (
                    weight * dt[i, component] * 2 / (a if component == 0 else b)
                )
                shear[component, j + (4 if component == 0 else 3)] += (
                    weight * Nt[i] * (1 if component == 0 else -1)
                )
    return N, membrane, bending, shear


@dataclass(frozen=True)
class ShellElement:
    a: float
    b: float
    thickness: float
    membrane: Array
    bending: Array
    shear: Array
    stiffness: Array
    behavior: str = "Shell-Thick"
    coefficients: Array | None = None
    local_coordinates: Array | None = None


def build(a: float, b: float, thickness: float, E: float, nu: float) -> ShellElement:
    if (
        not np.isfinite([a, b, thickness, E, nu]).all()
        or min(a, b, thickness, E) <= 0
        or not -1 < nu < 0.49
    ):
        raise BackendError(
            "SHELL_PARAMETERS_UNSUPPORTED",
            "MITC4 requires finite positive isotropic properties and nu<0.49",
        )
    D = E / (1 - nu * nu) * np.array([[1, nu, 0], [nu, 1, 0], [0, 0, (1 - nu) / 2]])
    A = thickness * D
    B = thickness**3 / 12 * D
    S = 5 / 6 * E / (2 * (1 + nu)) * thickness * np.eye(2)
    K = np.zeros((24, 24))
    for xi, eta in GAUSS:
        _, Bm, Bb, Bs = operators(a, b, xi, eta)
        K += (Bm.T @ A @ Bm + Bb.T @ B @ Bb + Bs.T @ S @ Bs) * a * b / 4
    if not np.isfinite(K).all():
        raise BackendError("NONFINITE_RESULT", "Non-finite MITC4 stiffness")
    return ShellElement(a, b, thickness, A, B, S, (K + K.T) / 2)


def transform(axes: Array, active_slots: tuple[int, ...], nodes: int = 4) -> Array:
    # The 3x3 validator is shared with beams; MITC4 uses eight 3-vector blocks.
    beam_transform(axes)
    full = np.kron(np.eye(nodes * 2), axes)
    columns = [6 * i + s for i in range(nodes) for s in active_slots]
    return np.asarray(full[:, columns], dtype=np.float64)


def uniform_load(area: float, traction_local: Array) -> Array:
    result = np.zeros((24, traction_local.shape[1]))
    for node in range(4):
        result[6 * node : 6 * node + 3] = traction_local * area / 4
    return result
