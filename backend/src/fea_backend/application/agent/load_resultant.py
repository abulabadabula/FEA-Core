"""Integrate source-model applied forces over a resolved model query scope."""

from dataclasses import dataclass
from math import fsum, isfinite
from typing import Literal
from uuid import UUID

from fea_backend.application.agent.query_scope import AXIS_INDEX, Axis, ResolvedScope
from fea_backend.domain.compilation import CompileSettings
from fea_backend.domain.models import Contract, Frame3D, NodalLoad, StaticCase
from fea_backend.domain.publication import RevisionDetail
from fea_backend.domain.spatial_connections import RigidFrameGeometry
from fea_backend.errors import BackendError
from fea_backend.preprocessing.geometry import frame_axes, norm, sub
from fea_backend.preprocessing.rigid_ends import expand_ends

_GEOMETRY = CompileSettings()


class LoadContribution(Contract):
    id: str
    target_id: str | None = None
    kind: str
    status: Literal["included", "unsupported"]
    force_N: float | None = None
    length_m: float | None = None


@dataclass(frozen=True)
class LoadResultant:
    subtotal_N: float
    contributions: tuple[LoadContribution, ...]
    matched_load_count: int
    clipped_load_count: int
    uncovered_count: int


def calculate_load_resultant(
    project_id: UUID,
    revision: RevisionDetail,
    scope: ResolvedScope,
    case_id: str,
    direction: Axis,
) -> LoadResultant:
    scope.require_revision(project_id, revision.metadata.revision_id)
    model = revision.canonical_model
    if model.dimension == 2 and direction == "Z":
        raise BackendError("PRECONDITION_FAILED", "A planar force query uses X or Y.")
    case = next(
        (case for case in model.load_cases if case.id == case_id and isinstance(case, StaticCase)),
        None,
    )
    if case is None:
        raise BackendError("PRECONDITION_FAILED", "Choose a saved linear static case.")

    factors: dict[str, float] = {}
    for term in case.patterns:
        factors[term.pattern_id] = factors.get(term.pattern_id, 0.0) + term.factor
    axis = AXIS_INDEX[direction]
    nodes = {node.id: node.coordinates for node in model.nodes}
    elements = {element.id: element for element in model.elements}
    end_geometry: dict[str, RigidFrameGeometry] | None = None
    rows: list[LoadContribution] = []
    matched = clipped = uncovered = 0
    for load in model.loads:
        factor = factors.get(load.pattern_id, 0.0)
        if factor == 0 or not scope.includes_entity(load.target_id):
            continue

        length = None
        if isinstance(load, NodalLoad):
            if not scope.contains_point(load.target_id, nodes[load.target_id]):
                continue
            force = factor * load.force[axis]
        elif load.kind == "uniform_frame":
            element = elements[load.target_id]
            start, end = (nodes[node_id] for node_id in element.node_ids)
            if isinstance(element, Frame3D) and element.end_geometry is not None:
                if end_geometry is None:
                    _, end_geometry, _ = expand_ends(
                        model, "spatial_rigid_3d", _GEOMETRY.length_tolerance
                    )
                # Source UDL includes the rigid portions of the shifted centroid line.
                start, end = end_geometry[element.id].centroid_coordinates
            interval = scope.clip_segment(element.id, start, end)
            if interval is None or interval[0] == interval[1]:
                continue
            length = norm(sub(end, start)) * (interval[1] - interval[0])
            clipped += int(interval != (0.0, 1.0))
            intensity = load.value[axis]
            if load.coordinate_system == "local":
                rotation = element.rotation if isinstance(element, Frame3D) else 0.0
                axes, _ = frame_axes(
                    start, end, model.dimension, rotation, _GEOMETRY.reference_axis
                )
                intensity = fsum(
                    value * basis[axis] for value, basis in zip(load.value, axes, strict=True)
                )
            force = intensity * length * factor
        else:
            if load.coordinate_system == "global" and load.value[axis] == 0:
                continue
            # A spatial bound alone cannot rule out a load with unhandled geometry.
            rows.append(
                LoadContribution(
                    id=load.id, target_id=load.target_id, kind=load.kind, status="unsupported"
                )
            )
            uncovered += 1
            continue
        matched += 1
        if not isfinite(force):
            raise BackendError("PRECONDITION_FAILED", "A load contribution exceeds numeric range.")
        if force != 0:
            rows.append(
                LoadContribution(
                    id=load.id,
                    target_id=load.target_id,
                    kind=load.kind,
                    status="included",
                    force_N=force,
                    length_m=length,
                )
            )

    weight_can_contribute = model.gravity is None or model.gravity[axis] != 0
    if weight_can_contribute and any(scope.includes_entity(element_id) for element_id in elements):
        for pattern in model.load_patterns:
            if factors.get(pattern.id, 0.0) != 0 and pattern.self_weight_multiplier != 0:
                rows.append(
                    LoadContribution(id=pattern.id, kind="self_weight", status="unsupported")
                )
                uncovered += 1

    try:
        subtotal = fsum(row.force_N for row in rows if row.force_N is not None)
    except OverflowError:
        raise BackendError(
            "PRECONDITION_FAILED", "The load subtotal exceeds numeric range."
        ) from None
    return LoadResultant(subtotal, tuple(rows), matched, clipped, uncovered)
