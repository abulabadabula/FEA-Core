"""CST and fully integrated bilinear Q4, small-strain isotropic elasticity.

Only element matrices are dense. No orientation repair, reduced integration,
stress smoothing, artificial rotations or near-incompressible stabilization.
"""

from dataclasses import dataclass
from itertools import product
from math import sqrt
from typing import Literal

import numpy as np

from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array

Mode = Literal["plane-stress", "plane-strain"]
SIGNS = np.array(((-1, -1), (1, -1), (1, 1), (-1, 1)), dtype=np.float64)


def constitutive(E: float, nu: float, mode: Mode) -> Array:
    if not np.isfinite((E, nu)).all() or E <= 0 or not -1 < nu < 0.5:
        raise BackendError("INPUT_INVALID", "Plane material requires finite E>0 and -1<nu<0.5")
    if mode not in ("plane-stress", "plane-strain"):
        raise BackendError("UNSUPPORTED_FEATURE", "Unknown plane constitutive behavior")
    if mode == "plane-strain" and nu >= 0.49:
        raise BackendError(
            "UNSUPPORTED_FEATURE", "Plane strain nu>=0.49 requires a verified locking treatment"
        )
    mu = E / (2 * (1 + nu))
    lam = E * nu / ((1 + nu) * (1 - 2 * nu)) if mode == "plane-strain" else E * nu / (1 - nu**2)
    result = np.array(((lam + 2 * mu, lam, 0), (lam, lam + 2 * mu, 0), (0, 0, mu)))
    if not np.isfinite(result).all():
        raise BackendError("NONFINITE_RESULT", "Plane constitutive matrix exceeds finite range")
    return result


def shape(count: int, xi: float, eta: float) -> tuple[Array, Array]:
    if count == 3:
        return np.array((1 - xi - eta, xi, eta)), np.array(((-1, -1), (1, 0), (0, 1)))
    if count != 4:
        raise BackendError("UNSUPPORTED_FEATURE", "Plane elements require 3 or 4 nodes")
    sx, sy = SIGNS.T
    return (1 + sx * xi) * (1 + sy * eta) / 4, np.column_stack(
        (sx * (1 + sy * eta) / 4, sy * (1 + sx * xi) / 4)
    )


@dataclass(frozen=True)
class IntegrationPoint:
    natural: tuple[float, float]
    shape: Array
    B: Array
    measure: float


@dataclass(frozen=True)
class PlaneElement:
    coordinates: Array
    D: Array
    E: float
    nu: float
    mode: Mode
    thickness: float
    points: tuple[IntegrationPoint, ...]
    stiffness: Array
    max_jacobian_condition: float

    def body_load(self, force: Array) -> Array:
        """Constant force per unit volume N/m^3, integrated over actual thickness."""
        result = np.zeros(2 * len(self.coordinates), dtype=np.float64)
        if force.shape != (2,) or not np.isfinite(force).all():
            raise BackendError("INPUT_INVALID", "Body force requires two finite global components")
        for point in self.points:
            result += (point.shape[:, None] * force * point.measure).ravel()
        return result

    def edge_load(self, edge: int, traction: Array) -> Array:
        """Constant global surface traction Pa, consistent two-node edge integral."""
        count = len(self.coordinates)
        if not 0 <= edge < count or traction.shape != (2,) or not np.isfinite(traction).all():
            raise BackendError("INPUT_INVALID", "Invalid edge or nonfinite global traction")
        other = (edge + 1) % count
        length = float(np.linalg.norm(self.coordinates[other] - self.coordinates[edge]))
        result = np.zeros((count, 2), dtype=np.float64)
        result[[edge, other]] = traction * self.thickness * length / 2
        return result.ravel()


def build_plane(
    coordinates: Array, E: float, nu: float, thickness: float, mode: Mode
) -> PlaneElement:
    count = len(coordinates)
    if (
        coordinates.shape != (count, 2)
        or count not in (3, 4)
        or not np.isfinite(coordinates).all()
        or not np.isfinite(thickness)
        or thickness <= 0
    ):
        raise BackendError("INPUT_INVALID", "Plane geometry/thickness is invalid")
    D = constitutive(E, nu, mode)
    xy = (
        coordinates - coordinates[0]
    )  # translation invariant Jacobian, no large origin cancellation
    g = 1 / sqrt(3)
    quadrature = (
        ((1 / 3, 1 / 3, 0.5),)
        if count == 3
        else tuple((xi, eta, 1.0) for xi, eta in ((-g, -g), (g, -g), (g, g), (-g, g)))
    )
    checks = ((0.0, 0.0),) if count == 3 else tuple(product((-1.0, 1.0), repeat=2))
    conditions = []
    for xi, eta in (*checks, *((a, b) for a, b, _ in quadrature)):
        _, derivatives = shape(count, xi, eta)
        jacobian = xy.T @ derivatives
        determinant = float(np.linalg.det(jacobian))
        if not np.isfinite(determinant) or determinant <= 0:
            raise BackendError(
                "INVALID_ELEMENT_JACOBIAN", "Clockwise, folded or degenerate plane element"
            )
        condition = float(np.linalg.cond(jacobian))
        if not np.isfinite(condition) or condition > 1e6:
            raise BackendError("ELEMENT_DISTORTION", "Plane Jacobian condition exceeds 1e6")
        conditions.append(condition)
    points = []
    stiffness = np.zeros((2 * count, 2 * count), dtype=np.float64)
    for xi, eta, weight in quadrature:
        N, derivatives = shape(count, xi, eta)
        jacobian = xy.T @ derivatives
        gradients = np.linalg.solve(jacobian.T, derivatives.T).T
        B = np.zeros((3, 2 * count), dtype=np.float64)
        B[0, 0::2], B[1, 1::2] = gradients[:, 0], gradients[:, 1]
        B[2, 0::2], B[2, 1::2] = gradients[:, 1], gradients[:, 0]
        measure = thickness * float(np.linalg.det(jacobian)) * weight
        stiffness += B.T @ D @ B * measure
        points.append(IntegrationPoint((xi, eta), N, B, measure))
    if not np.isfinite(stiffness).all() or not all(p.measure > 0 for p in points):
        raise BackendError("NONFINITE_RESULT", "Plane matrix/integration measure exceeds range")
    return PlaneElement(
        coordinates, D, E, nu, mode, thickness, tuple(points), stiffness, max(conditions)
    )
