"""Pure binary64 geometry; no stiffness, meshing, stabilization or engine conventions."""

import math

from fea_backend.domain.models import Vector

IDENTITY_AXES: tuple[Vector, Vector, Vector] = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def sub(a: Vector, b: Vector) -> Vector:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def dot(a: Vector, b: Vector) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def cross(a: Vector, b: Vector) -> Vector:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(a: Vector) -> float:
    return math.hypot(*a)


def scale(a: Vector, factor: float) -> Vector:
    return (a[0] * factor, a[1] * factor, a[2] * factor)


def frame_axes(
    a: Vector, b: Vector, dimension: int, rotation: float, reference: Vector
) -> tuple[tuple[Vector, Vector, Vector], bool]:
    x = scale(sub(b, a), 1 / norm(sub(b, a)))
    if dimension == 2:
        return (x, (-x[1], x[0], 0.0), (0.0, 0.0, 1.0)), False
    ref = scale(reference, 1 / norm(reference))
    fallback = abs(dot(x, ref)) >= 1 - 1e-12
    if fallback:
        ref = min(IDENTITY_AXES, key=lambda axis: abs(dot(axis, x)))
    y0 = sub(ref, scale(x, dot(ref, x)))
    y0 = scale(y0, 1 / norm(y0))
    z0 = cross(x, y0)
    c, s = math.cos(rotation), math.sin(rotation)
    y: Vector = (c * y0[0] + s * z0[0], c * y0[1] + s * z0[1], c * y0[2] + s * z0[2])
    z: Vector = (-s * y0[0] + c * z0[0], -s * y0[1] + c * z0[1], -s * y0[2] + c * z0[2])
    return (x, y, z), fallback


def plane_jacobians(points: tuple[Vector, ...]) -> tuple[float, ...]:
    # Triangle maps (0,0),(1,0),(0,1); Q4 maps (-1,-1),(1,-1),(1,1),(-1,1).
    if len(points) == 3:
        return (cross(sub(points[1], points[0]), sub(points[2], points[0]))[2],)
    points = tuple(sub(p, points[0]) for p in points)
    values = []
    g = 1 / math.sqrt(3)
    signs = ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))
    for xi, eta in (*signs, (0.0, 0.0), (-g, -g), (g, -g), (g, g), (-g, g)):
        derivatives = [(sx * (1 + sy * eta) / 4, sy * (1 + sx * xi) / 4) for sx, sy in signs]
        a = sum(p[0] * d[0] for p, d in zip(points, derivatives, strict=True))
        b = sum(p[0] * d[1] for p, d in zip(points, derivatives, strict=True))
        c = sum(p[1] * d[0] for p, d in zip(points, derivatives, strict=True))
        d = sum(p[1] * d[1] for p, d in zip(points, derivatives, strict=True))
        values.append(a * d - b * c)
    return tuple(values)


def point_on_segment(point: Vector, a: Vector, b: Vector, tolerance: float) -> bool:
    direction = sub(b, a)
    length2 = dot(direction, direction)
    if length2 <= tolerance * tolerance:
        return False
    t = dot(sub(point, a), direction) / length2
    return 0 < t < 1 and norm(sub(sub(point, a), scale(direction, t))) <= tolerance


def segment_crossing(a: Vector, b: Vector, c: Vector, d: Vector, tolerance: float) -> bool:
    u, v, w = sub(b, a), sub(d, c), sub(a, c)
    aa, bb, cc, dd, ee = dot(u, u), dot(u, v), dot(v, v), dot(u, w), dot(v, w)
    denom = aa * cc - bb * bb
    if aa == 0 or cc == 0 or abs(denom) <= 1e-14 * aa * cc:
        return False  # Collinear overlaps are separately diagnosed by interior-node checks.
    s, t = (bb * ee - cc * dd) / denom, (aa * ee - bb * dd) / denom
    return (
        0 < s < 1
        and 0 < t < 1
        and norm(sub(sub(scale(u, s), scale(v, t)), scale(w, -1))) <= tolerance
    )
