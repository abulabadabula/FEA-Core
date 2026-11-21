"""Pure geometric contract for ordered Cartesian-plane CST/Q4 surfaces."""

import math

from fea_backend.domain.models import Vector
from fea_backend.errors import BackendError
from fea_backend.preprocessing.geometry import cross, dot, norm, scale, sub


def mapped_jacobians(local: tuple[tuple[float, float], ...]) -> tuple[float, ...]:
    if len(local) == 3:
        a, b, c = local
        return ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]),)
    result = []
    g = 1 / math.sqrt(3)
    for x, y in (
        (-1.0, -1.0),
        (1.0, -1.0),
        (1.0, 1.0),
        (-1.0, 1.0),
        (-g, -g),
        (g, -g),
        (g, g),
        (-g, g),
    ):
        dx = [sx * (1 + sy * y) / 4 for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        dy = [sy * (1 + sx * x) / 4 for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        J = [[sum(d[i] * local[i][j] for i in range(4)) for j in range(2)] for d in (dx, dy)]
        result.append(J[0][0] * J[1][1] - J[0][1] * J[1][0])
    return tuple(result)


def planar_axes(
    points: tuple[Vector, ...],
) -> tuple[tuple[Vector, Vector, Vector], float, tuple[tuple[float, float], ...]]:
    if len(points) not in (3, 4):
        raise BackendError(
            "SHELL_GEOMETRY_UNSUPPORTED",
            "Only three-node membranes and four-node surfaces verified",
        )
    edges = [norm(sub(points[(i + 1) % len(points)], p)) for i, p in enumerate(points)]
    if min(edges) <= 1e-12 or max(edges) / min(edges) > 1e4:
        raise BackendError(
            "SHELL_GEOMETRY_INVALID", "Degenerate or excessive-aspect planar surface"
        )
    ex = scale(sub(points[1], points[0]), 1 / edges[0])
    normal = cross(ex, sub(points[-1], points[0]))
    if norm(normal) <= 1e-10 * max(edges):
        raise BackendError("SHELL_GEOMETRY_INVALID", "Degenerate planar surface normal")
    ez = scale(normal, 1 / norm(normal))
    ey = cross(ez, ex)
    axes = (ex, ey, ez)
    axis = max(range(3), key=lambda i: abs(ez[i]))
    if any(p[axis] != points[0][axis] for p in points):
        raise BackendError(
            "SHELL_ORIENTATION_UNSUPPORTED", "Production surfaces must be parallel to XY/XZ/YZ"
        )
    local = tuple((dot(sub(p, points[0]), ex), dot(sub(p, points[0]), ey)) for p in points)
    determinants = mapped_jacobians(local)
    if min(determinants) <= 1e-8 * max(edges) ** 2:
        raise BackendError(
            "SHELL_GEOMETRY_INVALID", "Concave, crossed, inverted or excessively distorted surface"
        )
    area = (
        sum(
            local[i][0] * local[(i + 1) % len(local)][1]
            - local[(i + 1) % len(local)][0] * local[i][1]
            for i in range(len(local))
        )
        / 2
    )
    return axes, area, local
