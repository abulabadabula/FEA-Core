"""Mesh-aligned static building resultants from verified FE actions and frozen loads.

Story cuts report upper-on-lower action. Pier bottom is minus the selected patch's
bottom nodal actions; pier top is plus its top actions. All moments use the declared
story origin at the interface elevation. No stress extrapolation or averaging.
"""

import json
from collections.abc import Callable
from typing import Any

import numpy as np
from numpy.typing import NDArray

from fea_backend.domain.building_results import PIER_FIELDS, STORY_FIELDS
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import CanonicalModel, Dof
from fea_backend.domain.results import QualityMetric, QualityReport
from fea_backend.domain.shell_results import ShellMemberResult, ShellRawData
from fea_backend.domain.spatial_results import SpatialSubmember
from fea_backend.errors import BackendError
from fea_backend.postprocessing.inputs import pattern_factors

Array = NDArray[np.float64]
DOFS: tuple[Dof, ...] = ("UX", "UY", "UZ", "RX", "RY", "RZ")


def wrench(action: Array, position: Array, origin: Array) -> Array:
    return np.concatenate((action[:3], action[3:] + np.cross(position - origin, action[:3])))


def centroid(points: Array) -> Array:
    """True area centroid of a convex planar triangle/quad (not vertex averaging)."""
    areas = np.array(
        [
            np.linalg.norm(np.cross(points[i] - points[0], points[i + 1] - points[0])) / 2
            for i in range(1, len(points) - 1)
        ]
    )
    centres = np.array(
        [(points[0] + points[i] + points[i + 1]) / 3 for i in range(1, len(points) - 1)]
    )
    return np.asarray(areas @ centres / areas.sum())


def aggregate_building(
    model: AnalysisModel,
    data: ShellRawData,
    requested: set[str],
    report: QualityReport,
    append: Callable[..., None],
) -> QualityReport:
    source = CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"])
    building = source.building
    if building is None:
        if requested & set(STORY_FIELDS + PIER_FIELDS):
            raise BackendError(
                "BUILDING_DEFINITION_INVALID", "Building outputs require explicit definitions"
            )
        return report
    if data.engine != "native-connected-3d" or not data.connection_cases:
        raise BackendError(
            "UNSUPPORTED_FEATURE", "Building summaries require verified spatial MPC actions"
        )
    xyz = {n.source_id: np.asarray(n.coordinates) for n in model.nodes}
    dofs = {(e.node_id, e.dof): e.index for e in model.dof_map.entries}
    elements = {e.analysis_id: e for e in model.elements}
    factors = pattern_factors(model)
    tol = model.settings.length_tolerance
    metrics = list(report.metrics)
    policy = report.policy

    def vector_wrench(vector: Array, origin: Array, selected: set[str]) -> Array:
        out = np.zeros(6)
        for node in sorted(selected):
            action = np.array([vector[dofs[node, d]] if (node, d) in dofs else 0.0 for d in DOFS])
            out += wrench(action, xyz[node], origin)
        return out

    def compare(name: str, case_id: str, actual: Array, expected: Array) -> None:
        for suffix, sl, unit, floor in (
            ("force", slice(0, 3), "N", policy.force_absolute),
            ("moment", slice(3, 6), "N*m", policy.moment_absolute),
        ):
            error = float(np.max(np.abs(actual[sl] - expected[sl])))
            scale = float(max(np.max(np.abs(actual[sl])), np.max(np.abs(expected[sl]))))
            warning = floor + policy.warning_relative * scale
            failure = floor + policy.failure_relative * scale
            metrics.append(
                QualityMetric.model_validate(
                    dict(
                        name=name + ":" + suffix,
                        case_id=case_id,
                        unit=unit,
                        error=error,
                        scale=scale,
                        warning_limit=warning,
                        failure_limit=failure,
                        status="failed"
                        if error > failure
                        else "warning"
                        if error > warning
                        else "passed",
                        basis=(
                            "Global nodal FE wrenches versus frozen physical loads; "
                            "MPC and rigid-zone transfer included"
                        ),
                    )
                )
            )

    for case, connection in zip(data.cases, data.connection_cases, strict=True):
        pf = factors[case.case_id]
        # Per-element global nodal actions, retaining physical/generated endpoint positions.
        actions: dict[str, list[tuple[str, Array]]] = {}
        members: tuple[SpatialSubmember | ShellMemberResult, ...] = (*data.submembers, *data.shells)
        for member in members:
            raw_case = next(c for c in member.cases if c.case_id == case.case_id)
            local = np.asarray(raw_case.end_actions).reshape(-1, 2, 3)
            global_actions = (local @ np.asarray(member.local_axes)).reshape(-1, 6)
            actions.setdefault(member.entity_id, []).extend(
                zip(member.node_ids, global_actions, strict=True)
            )
        nodal, zone_equivalent = np.zeros(len(dofs)), np.zeros(len(dofs))
        distributed: dict[str, list[tuple[Array, Array]]] = {}
        zones: list[tuple[Array, Array, Array]] = []
        for load in model.loads:
            factor = pf.get(load.pattern_id, 0.0)
            if load.kind == "nodal":
                target = zone_equivalent if load.rigid_zone_parent is not None else nodal
                for index, value in load.nodal_values:
                    target[index] += factor * value
                continue
            e = elements[load.target_analysis_id]
            q = factor * np.asarray(load.values)
            if load.coordinate_system == "local":
                q = q @ np.asarray(e.local_axes)
            points = np.array([model.nodes[i].coordinates for i in e.node_indices])
            position = np.mean(points, axis=0) if load.kind == "uniform_frame" else centroid(points)
            distributed.setdefault(e.source_id, []).append(
                (np.concatenate((q * e.measure, np.zeros(3))), position)
            )
            if load.kind == "uniform_frame" and e.rigid_ends is not None:
                for start, end in zip(
                    e.rigid_ends.centroid_coordinates, e.rigid_ends.face_coordinates, strict=True
                ):
                    zones.append((np.asarray(start), np.asarray(end), q))

        def physical_zone_wrench(
            cut: float, origin: Array, zones: list[tuple[Array, Array, Array]] = zones
        ) -> Array:
            total = np.zeros(6)
            for a, b, q in zones:
                a_above, b_above = a[2] > cut + tol, b[2] > cut + tol
                if not (a_above or b_above):
                    continue
                first, last = a, b
                if a_above != b_above:
                    # An endpoint inside the cut tolerance may already lie above
                    # the mathematical plane. Never extrapolate outside the load span.
                    fraction = float(np.clip((cut - a[2]) / (b[2] - a[2]), 0.0, 1.0))
                    intersection = a + (b - a) * fraction
                    first, last = (a, intersection) if a_above else (intersection, b)
                force = q * np.linalg.norm(last - first)
                total += wrench(np.concatenate((force, np.zeros(3))), (first + last) / 2, origin)
            return total

        def applied_wrench(
            ids: set[str],
            origin: Array,
            distributed: dict[str, list[tuple[Array, Array]]] = distributed,
        ) -> Array:
            total = np.zeros(6)
            for identity in sorted(ids):
                for force, point in distributed.get(identity, ()):
                    total += wrench(force, point, origin)
            return total

        def action_wrench(
            ids: set[str],
            origin: Array,
            selected: set[str],
            actions: dict[str, list[tuple[str, Array]]] = actions,
        ) -> Array:
            total = np.zeros(6)
            for identity in sorted(ids):
                for node, action in actions[identity]:
                    if node in selected:
                        total += wrench(action, xyz[node], origin)
            return total

        bottom = building.base_elevation
        for story in building.stories:
            height = story.elevation - bottom
            origin = np.array((*story.origin_xy, bottom))
            base_meta: dict[str, Any] = dict(
                building_id=building.id,
                story_id=story.id,
                definition_id=story.id,
                story_height=height,
            )

            def emit(
                field: str,
                names: tuple[str, ...],
                values: Array,
                coordinates: Array,
                location: dict[str, Any],
                case_id: str = case.case_id,
            ) -> None:
                if field not in requested:
                    return
                unit = (
                    "N*m"
                    if field.endswith("moment")
                    else "N"
                    if field.endswith("force")
                    else "1"
                    if field.endswith("ratio")
                    else "rad"
                    if field.endswith("rotation")
                    else "m"
                )
                append(
                    field=field,
                    unit=unit,
                    coordinate_system="global",
                    location="section_cut" if field.endswith(("force", "moment")) else "story",
                    entity_id=location["definition_id"],
                    case_id=case_id,
                    component_names=names,
                    components=tuple(float(v) for v in values),
                    coordinates=tuple(float(v) for v in coordinates),
                    building_location=location,
                )

            reference = dict(
                base_meta,
                elevation=story.elevation,
                interface="level",
                basis="declared_rigid_floor_reference",
                reference_node_id=story.reference_node_id,
            )
            u = np.asarray(case.displacements)
            emit(
                "story_translation",
                ("UX", "UY", "UZ"),
                np.array([u[dofs[story.reference_node_id, d]] for d in DOFS[:3]]),
                xyz[story.reference_node_id],
                reference,
            )
            emit(
                "story_rotation",
                ("RZ",),
                np.array([u[dofs[story.reference_node_id, "RZ"]]]),
                xyz[story.reference_node_id],
                reference,
            )
            monitors = []
            for pair in story.drift_pairs:
                drift = np.array(
                    [
                        u[dofs[pair.top_node_id, d]] - u[dofs[pair.bottom_node_id, d]]
                        for d in DOFS[:2]
                    ]
                )
                meta = dict(
                    base_meta,
                    elevation=story.elevation,
                    interface="monitor",
                    basis="paired_physical_nodes",
                    monitor_pair_id=pair.id,
                    top_node_id=pair.top_node_id,
                    bottom_node_id=pair.bottom_node_id,
                )
                emit("story_drift", ("DX", "DY"), drift, xyz[pair.top_node_id], meta)
                emit("story_drift_ratio", ("DX", "DY"), drift / height, xyz[pair.top_node_id], meta)
                monitors.append((pair.id, drift / height, xyz[pair.top_node_id], meta))
            maxima = []
            controls = []
            for i, name in enumerate(("DX", "DY")):
                # Stable ID tie-break, independent of the source monitor declaration order.
                controlling = min(monitors, key=lambda v: (-abs(v[1][i]), v[0]))
                maxima.append(float(controlling[1][i]))
                controls.append(
                    dict(
                        component=name,
                        coordinates=tuple(float(v) for v in controlling[2]),
                        location=dict(controlling[3], basis="maximum_absolute_monitor_drift"),
                    )
                )
            if "story_max_drift_ratio" in requested:
                append(
                    field="story_max_drift_ratio",
                    unit="1",
                    coordinate_system="global",
                    location="story",
                    entity_id=story.id,
                    case_id=case.case_id,
                    component_names=("DX", "DY"),
                    components=tuple(maxima),
                    co_occurring_vector=False,
                    building_controls=tuple(controls),
                    building_location=dict(
                        base_meta,
                        elevation=story.elevation,
                        interface="level",
                        basis="componentwise_monitor_extrema",
                    ),
                )
            upper = {n for n, p in xyz.items() if p[2] > bottom + tol}
            lower = set(xyz) - upper
            selected = {
                identity for identity, rows in actions.items() if any(n in upper for n, _ in rows)
            }
            zone = physical_zone_wrench(bottom, origin)
            internal = (
                -action_wrench(selected, origin, lower)
                - vector_wrench(np.asarray(connection.constraint_actions), origin, upper)
                + zone
                - vector_wrench(zone_equivalent, origin, upper)
            )
            external = (
                vector_wrench(nodal + np.asarray(connection.support_reactions), origin, upper)
                + applied_wrench(selected, origin)
                + zone
            )
            compare("story_cut:" + story.id, case.case_id, internal, external)
            cut_meta = dict(
                base_meta, elevation=bottom, interface="bottom", basis="mesh_aligned_upper_assembly"
            )
            emit("story_force", ("FX", "FY", "FZ"), internal[:3], origin, cut_meta)
            emit("story_moment", ("MX", "MY", "MZ"), internal[3:], origin, cut_meta)
            for pier in building.piers:
                if pier.story_id != story.id:
                    continue
                ids = set(pier.element_ids)
                compare(
                    "pier_patch:" + pier.id,
                    case.case_id,
                    action_wrench(ids, origin, set(xyz)),
                    -applied_wrench(ids, origin),
                )
                for interface, elevation, sign in (
                    ("bottom", bottom, -1),
                    ("top", story.elevation, 1),
                ):
                    pier_origin = np.array((*story.origin_xy, elevation))
                    boundary = {n for n, p in xyz.items() if abs(p[2] - elevation) <= tol}
                    resultant = sign * action_wrench(ids, pier_origin, boundary)
                    meta = dict(
                        base_meta,
                        definition_id=pier.id,
                        elevation=elevation,
                        interface=interface,
                        basis="mesh_aligned_pier_interface",
                    )
                    emit("pier_force", ("FX", "FY", "FZ"), resultant[:3], pier_origin, meta)
                    emit("pier_moment", ("MX", "MY", "MZ"), resultant[3:], pier_origin, meta)
            bottom = story.elevation
    status = (
        "failed"
        if any(m.status == "failed" for m in metrics)
        else "warning"
        if any(m.status == "warning" for m in metrics)
        else "passed"
    )
    return QualityReport(
        policy=policy,
        status=status,
        metrics=tuple(metrics),
        equilibrium_origin=report.equilibrium_origin,
    )
