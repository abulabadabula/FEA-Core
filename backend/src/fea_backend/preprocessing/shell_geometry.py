"""Pure geometric MITC4 rectangular-shell contract; no numerical/transport imports."""

from fea_backend.domain.models import Dof, Vector
from fea_backend.errors import BackendError
from fea_backend.preprocessing.geometry import cross, dot, norm, scale, sub

SURFACE_FORMULATIONS = {
    "Shell-Thick": "mindlin_mitc4",
    "Membrane": "q4_membrane",
    "Plate-Thin": "kirchhoff_adini",
    "Shell-Thin": "q4_adini",
}


def require_surface_load(behavior: str, local: Vector) -> None:
    unsupported = (
        local[2:] if behavior == "Membrane" else (local[:2] if behavior == "Plate-Thin" else ())
    )
    if max((abs(v) for v in unsupported), default=0) > 1e-12 * max(
        max(abs(v) for v in local), 1e-300
    ):
        raise BackendError(
            "SURFACE_LOAD_UNSUPPORTED", "Surface load exceeds behavior displacement space"
        )


def rectangle_axes(
    points: tuple[Vector, ...],
) -> tuple[tuple[Vector, Vector, Vector], float, float]:
    if len(points) != 4:
        raise BackendError(
            "SHELL_GEOMETRY_UNSUPPORTED", "MITC4 requires four ordered rectangle nodes"
        )
    x, y = sub(points[1], points[0]), sub(points[3], points[0])
    a, b = norm(x), norm(y)
    if min(a, b) <= 1e-12 or max(a / b, b / a) > 1e4:
        raise BackendError("SHELL_GEOMETRY_INVALID", "Degenerate or excessive-aspect rectangle")
    if abs(dot(x, y)) > 1e-12 * a * b or norm(sub(sub(points[2], points[1]), y)) > 1e-12 * max(
        a, b
    ):
        raise BackendError(
            "SHELL_GEOMETRY_UNSUPPORTED", "Only planar ordered rectangular shells verified"
        )
    ex, ey = scale(x, 1 / a), scale(y, 1 / b)
    return (ex, ey, cross(ex, ey)), a, b


def surface_geometry(
    points: tuple[Vector, ...], behavior: str, policy: str
) -> tuple[tuple[Vector, Vector, Vector], float, tuple[tuple[float, float], ...]]:
    if policy == "planar_surface_cartesian" and behavior in {"Membrane", "Shell-Thick"}:
        from fea_backend.preprocessing.planar_geometry import planar_axes

        if len(points) == 3 and behavior != "Membrane":
            raise BackendError("SHELL_GEOMETRY_UNSUPPORTED", "Triangle bending is not verified")
        return planar_axes(points)
    axes, a, b = rectangle_axes(points)
    return axes, a * b, ((0.0, 0.0), (a, 0.0), (a, b), (0.0, b))


def surface_formulation(behavior: str, nodes: int) -> str:
    return (
        "cst_membrane" if behavior == "Membrane" and nodes == 3 else SURFACE_FORMULATIONS[behavior]
    )


def shell_dofs(
    points: tuple[Vector, ...],
    behavior: str = "Shell-Thick",
    policy: str = "rectangular_surface_cartesian",
) -> tuple[Dof, ...]:
    axes, _, _ = surface_geometry(points, behavior, policy)
    axis = max(range(3), key=lambda i: abs(axes[2][i]))
    if any(p[axis] != points[0][axis] for p in points):
        raise BackendError(
            "SHELL_ORIENTATION_UNSUPPORTED", "Production MITC4 planes must be parallel to XY/XZ/YZ"
        )
    rotations: tuple[Dof, ...] = ("RX", "RY", "RZ")
    translations: tuple[Dof, ...] = ("UX", "UY", "UZ")
    if behavior == "Membrane":
        return tuple(d for i, d in enumerate(translations) if i != axis)
    if behavior == "Plate-Thin":
        return (translations[axis], *(d for i, d in enumerate(rotations) if i != axis))
    if behavior not in SURFACE_FORMULATIONS:
        raise BackendError("UNSUPPORTED_FEATURE", "Unverified surface behavior")
    return ("UX", "UY", "UZ", *(d for i, d in enumerate(rotations) if i != axis))
