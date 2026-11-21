"""Constant-section EB/truss recovery from portable end actions and compiled loads."""

from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from fea_backend.domain.models import Vector

Array = NDArray[np.float64]


@dataclass(frozen=True)
class Observation:
    x: float
    force: tuple[float | None, ...]
    moment: tuple[float | None, ...]
    translation: tuple[float | None, ...]


@dataclass(frozen=True)
class MemberView:
    entity_id: str
    analysis_id: str
    child_id: str
    case_id: str
    kind: Literal["truss2d", "frame2d", "frame3d"]
    start: float
    length: float
    origin: Vector
    axes: tuple[Vector, Vector, Vector]
    node_ids: tuple[str, str]
    d: Array  # 12 slots: x,y,z,rx,ry,rz at i then j; unavailable DOFs not exported
    actions: Array  # same order; local nodal actions, not section traction
    q: Array
    area: float
    EA: float
    EIy: float
    EIz: float
    GJ: float
    release_i: tuple[str, ...]
    release_j: tuple[str, ...]
    observations: tuple[Observation, ...]
    GAy: float | None = None
    GAz: float | None = None

    @property
    def planar(self) -> bool:
        return self.kind != "frame3d"

    @property
    def beam(self) -> bool:
        return self.kind != "truss2d"


@dataclass(frozen=True)
class Recovered:
    force: Array
    moment: Array
    translation: Array
    rotation: Array


def coefficients(member: MemberView) -> Array:
    """u is quadratic, transverse EB displacement quartic; end translations fix slopes.

    N'= -qx; Vy'= -qy; Vz'= -qz; Mz'= -Vy; My'= Vz.
    EIz*v''=Mz, EIy*w''=-My. Released slopes need no invented joint rotation.
    """
    m, length = member, member.length
    p = np.zeros((3, 5), dtype=np.float64)
    p[:, 0] = m.d[:3]
    p[0, 1:3] = [-m.actions[0] / m.EA, -m.q[0] / (2 * m.EA)]
    if not m.beam:
        p[1, 1] = (m.d[7] - m.d[1]) / length
        return p
    p[1, 2:] = [-m.actions[5] / (2 * m.EIz), m.actions[1] / (6 * m.EIz), m.q[1] / (24 * m.EIz)]
    if m.GAy is not None:
        p[1, 2] -= m.q[1] / (2 * m.GAy)
    p[1, 1] = (m.d[7] - sum(p[1, k] * length**k for k in (0, 2, 3, 4))) / length
    if not m.planar:
        p[2, 2:] = [m.actions[4] / (2 * m.EIy), m.actions[2] / (6 * m.EIy), m.q[2] / (24 * m.EIy)]
        if m.GAz is not None:
            p[2, 2] -= m.q[2] / (2 * m.GAz)
        p[2, 1] = (m.d[8] - sum(p[2, k] * length**k for k in (0, 2, 3, 4))) / length
    return p


def recover(member: MemberView, x: float) -> Recovered:
    m = member
    f = -m.actions[:3] - m.q * x
    moment = -m.actions[3:6] + np.cross([x, 0.0, 0.0], m.actions[:3] + m.q * x / 2)
    p = coefficients(m)
    u = np.array([np.polynomial.polynomial.polyval(x, row) for row in p], dtype=np.float64)
    slopes = np.array(
        [np.polynomial.polynomial.polyval(x, np.polynomial.polynomial.polyder(row)) for row in p],
        dtype=np.float64,
    )
    theta = np.array([0.0, -slopes[2], slopes[1]], dtype=np.float64)
    if m.GAy is not None and m.GAz is not None:
        theta[2] -= f[1] / m.GAy
        theta[1] += f[2] / m.GAz
    if not m.planar:
        initial = m.d[3]
        if "RX" in m.release_i:
            initial = m.d[9] - moment[0] * m.length / m.GJ
        theta[0] = initial + moment[0] * x / m.GJ
    return Recovered(f, moment, u, theta)


def stations(member: MemberView) -> tuple[float, ...]:
    """Include source stations and numerical polynomial stationary candidates, not a grid claim."""
    values = {0.0, member.length, *(s.x for s in member.observations)}
    polynomials = list(coefficients(member))
    if member.GAy is not None and member.GAz is not None:
        for row, slot, rigidity in (
            (polynomials[1], 1, member.GAy),
            (polynomials[2], 2, member.GAz),
        ):
            theta_poly = np.polynomial.polynomial.polyder(row).copy()
            theta_poly[0] += member.actions[slot] / rigidity
            theta_poly[1] += member.q[slot] / rigidity
            polynomials.append(theta_poly)
    # Moment extrema occur where transverse shear is zero; displacement/rotation extrema
    # come from first/second derivatives of the EB displacement polynomial.
    for j in (1, 2):
        if member.q[j]:
            x = -member.actions[j] / member.q[j]
            if 0 < x < member.length:
                values.add(float(x))
    for row in polynomials:
        for order in (1, 2):
            derivative = np.polynomial.polynomial.polyder(row, m=order)
            # Solve on t=x/L. Deflate roundoff-zero boundary factors before finding roots:
            # a free UDL end has a double curvature root, otherwise split by sqrt(eps).
            scaled = derivative * member.length ** np.arange(len(derivative))
            for boundary in (0.0, 1.0):
                while len(scaled) > 1:
                    bound = 32 * np.finfo(np.float64).eps * float(np.sum(np.abs(scaled)))
                    if abs(np.polynomial.polynomial.polyval(boundary, scaled)) > bound:
                        break
                    scaled = np.polynomial.polynomial.polydiv(scaled, [-boundary, 1.0])[0]
            for root in np.polynomial.polynomial.polyroots(scaled):
                if abs(root.imag) <= 1e-10 * max(1.0, abs(root.real)):
                    x = float(root.real) * member.length
                    if 0 < x < member.length:
                        values.add(x)
    # Nearly identical roots otherwise create artificial duplicate positions in envelopes.
    result: list[float] = []
    for x in sorted(values):
        if not result or x - result[-1] > 1e-12 * max(1.0, member.length):
            result.append(x)
    return tuple(result)
