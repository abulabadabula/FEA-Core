"""Explicit physical joints, shifted centroids, fully rigid arms and elastic faces."""

from hashlib import sha256
from math import isfinite

from fea_backend.domain.models import CanonicalModel, Frame3D, Node, Vector
from fea_backend.domain.spatial_connections import RigidFrameGeometry
from fea_backend.errors import BackendError
from fea_backend.preprocessing.geometry import norm, scale, sub


def expand_ends(
    model: CanonicalModel, policy: str, tolerance: float
) -> tuple[tuple[Node, ...], dict[str, RigidFrameGeometry], dict[str, tuple[str, str]]]:
    original = {n.id: n for n in model.nodes}
    extras = []
    geometry = {}
    origins = {}
    for e in model.elements:
        if not isinstance(e, Frame3D) or e.end_geometry is None:
            continue
        if model.dimension != 3 or policy != "spatial_rigid_3d":
            raise BackendError(
                "UNSUPPORTED_FEATURE", "Frame end geometry requires spatial_rigid_3d"
            )
        definition = e.end_geometry
        physical = tuple(original[n].coordinates for n in e.node_ids)
        ci: Vector = sub(physical[0], scale(definition.offset_i, -1))
        cj: Vector = sub(physical[1], scale(definition.offset_j, -1))
        L = norm(sub(cj, ci))
        if not isfinite(L) or not all(isfinite(v) for p in (ci, cj) for v in p):
            raise BackendError("FRAME_END_GEOMETRY_INVALID", "Nonfinite shifted centroid geometry")
        if L <= tolerance or L - definition.rigid_length_i - definition.rigid_length_j <= tolerance:
            raise BackendError("FRAME_END_GEOMETRY_INVALID", "Rigid ends consume the elastic span")
        axis = scale(sub(cj, ci), 1 / L)
        fi: Vector = sub(ci, scale(axis, -definition.rigid_length_i))
        fj: Vector = sub(cj, scale(axis, definition.rigid_length_j))
        ids = tuple(
            f"rigidface:{sha256(e.id.encode()).hexdigest()[:24]}:{side}" for side in ("i", "j")
        )
        if any(n in original or n in origins for n in ids):
            raise BackendError(
                "GENERATED_ID_COLLISION", "Explicit source ID collides with rigid face"
            )
        for n, p, ref in zip(ids, (fi, fj), e.node_ids, strict=True):
            if max(abs(v) for v in p) > 1e12:
                raise BackendError(
                    "COORDINATE_RANGE", "Generated rigid face exceeds coordinate range"
                )
            extras.append(Node(id=n, coordinates=p))
            origins[n] = (e.id, ref)
        geometry[e.id] = RigidFrameGeometry(
            physical_node_ids=e.node_ids,
            physical_coordinates=(physical[0], physical[1]),
            centroid_coordinates=(ci, cj),
            face_coordinates=(fi, fj),
            face_node_ids=(ids[0], ids[1]),
            definition=definition,
        )
    return tuple(extras), geometry, origins
