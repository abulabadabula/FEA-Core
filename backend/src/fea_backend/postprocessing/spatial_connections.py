"""Independent source MPC/rigid geometry reconstruction; no numerical solver imports."""

import json
from typing import Any

import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import splu

from fea_backend.domain.models import CanonicalModel, Frame3D
from fea_backend.errors import BackendError

DOFS = ("UX", "UY", "UZ", "RX", "RY", "RZ")


def prepare(model: Any, data: Any, metric: Any, policy: Any) -> tuple[Any, Any]:
    reduction = model.spatial_reduction
    if reduction is None or data.spatial_reduction != reduction:
        raise BackendError("RESULT_BINDING_INVALID", "Spatial affine map differs from frozen model")
    source = CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"])
    nodes = {n.source_id: n for n in model.nodes}
    index = {(e.node_id, e.dof): e.index for e in model.dof_map.entries}
    originals = {n.id: np.array(n.coordinates) for n in source.nodes}
    expected = []

    def add(
        cid: str, kind: str, node: str, d: str, row: dict[int, float], rhs: float = 0.0
    ) -> None:
        expected.append((cid, kind, node, d, {i: v for i, v in row.items() if v != 0}, rhs))

    for e in model.dof_map.entries:
        if e.prescribed_value is not None:
            add("support", "support", e.node_id, e.dof, {e.index: 1.0}, e.prescribed_value)

    def rigid(cid: str, kind: str, ref: str, slave: str, dofs: Any) -> None:
        delta = np.array(nodes[slave].coordinates) - nodes[ref].coordinates
        x, y, z = delta
        B = np.array(
            [
                [1, 0, 0, 0, z, -y],
                [0, 1, 0, -z, 0, x],
                [0, 0, 1, y, -x, 0],
                [0, 0, 0, 1, 0, 0],
                [0, 0, 0, 0, 1, 0],
                [0, 0, 0, 0, 0, 1],
            ],
            dtype=float,
        )
        for d in dofs:
            row = {index[slave, d]: 1.0}
            for j, v in enumerate(B[DOFS.index(d)]):
                if v:
                    row[index[ref, DOFS[j]]] = -float(v)
            add(cid, kind, slave, d, row)

    for c in sorted(source.constraints, key=lambda c: c.id):
        if c.kind == "Diaphragm":
            assert c.diaphragm is not None
            ref = c.diaphragm.reference_node_id
            if any(
                abs(originals[n][2] - originals[ref][2]) > model.settings.length_tolerance
                for n in c.node_ids
            ):
                raise BackendError("RESULT_MAPPING_INVALID", "Noncoplanar diaphragm source")
            for n in sorted(c.node_ids):
                if n != ref:
                    rigid(c.id, c.kind, ref, n, ("UX", "UY"))
        elif c.kind == "Body":
            assert c.body is not None
            ref = c.body.reference_node_id
            for n in sorted(c.node_ids):
                if n != ref:
                    rigid(c.id, c.kind, ref, n, c.dofs)
        else:
            ref = c.node_ids[0]
            for n in c.node_ids[1:]:
                if not np.array_equal(originals[n], originals[ref]):
                    raise BackendError("RESULT_MAPPING_INVALID", "Noncoincident Equal source")
                for d in c.dofs:
                    add(c.id, c.kind, n, d, {index[n, d]: 1.0, index[ref, d]: -1.0})
    elements = {e.source_id: e for e in model.elements}
    expected_generated = set()
    for frame in sorted((e for e in source.elements if isinstance(e, Frame3D)), key=lambda e: e.id):
        e = elements[frame.id]
        if frame.end_geometry is None:
            if e.rigid_ends is not None:
                raise BackendError("RESULT_MAPPING_INVALID", "Unexpected rigid ends")
            continue
        g = e.rigid_ends
        if g is None or g.definition != frame.end_geometry or g.physical_node_ids != frame.node_ids:
            raise BackendError("RESULT_MAPPING_INVALID", "Rigid source geometry differs")
        p = np.array([originals[n] for n in frame.node_ids])
        centroid = p + np.array([frame.end_geometry.offset_i, frame.end_geometry.offset_j])
        axis = (centroid[1] - centroid[0]) / np.linalg.norm(centroid[1] - centroid[0])
        faces = (
            centroid
            + np.array([frame.end_geometry.rigid_length_i, -frame.end_geometry.rigid_length_j])[
                :, None
            ]
            * axis
        )
        if (
            not np.allclose(g.physical_coordinates, p, rtol=0, atol=1e-12)
            or not np.allclose(g.centroid_coordinates, centroid, rtol=1e-12, atol=1e-12)
            or not np.allclose(g.face_coordinates, faces, rtol=1e-12, atol=1e-12)
            or tuple(model.nodes[i].source_id for i in e.node_indices) != g.face_node_ids
            or not np.isclose(
                e.measure, np.linalg.norm(faces[1] - faces[0]), rtol=1e-12, atol=1e-12
            )
        ):
            raise BackendError("RESULT_MAPPING_INVALID", "Rigid centroid/face map differs")
        for i, (ref, face) in enumerate(zip(g.physical_node_ids, g.face_node_ids, strict=True)):
            n = nodes[face]
            expected_generated.add(face)
            if (
                n.generated_for_member != frame.id
                or n.rigid_reference_node_id != ref
                or not np.allclose(n.coordinates, faces[i], rtol=1e-12, atol=1e-12)
            ):
                raise BackendError("RESULT_MAPPING_INVALID", "Generated elastic face differs")
            rigid("rigid-end:" + frame.id, "rigid_arm", ref, face, DOFS)
    if {
        n.source_id for n in model.nodes if n.generated_for_member is not None
    } != expected_generated:
        raise BackendError("RESULT_MAPPING_INVALID", "Unexpected internal end faces")
    # Independently audit original-line loads and every rigid-zone resultant.
    loads = {v.id: v for v in source.loads}
    materials = {m.id: m for m in source.materials}
    patterns = {p.id: p for p in source.load_patterns}
    expected_loads = {}
    for load in model.loads:
        if load.kind != "uniform_frame":
            continue
        e = next(e for e in model.elements if e.analysis_id == load.target_analysis_id)
        if e.rigid_ends is None:
            continue
        R = np.array(e.local_axes)
        if load.origin == "self_weight":
            q = (
                np.array(source.gravity)
                * materials[e.section.material_id].mass_density
                * e.section.A
                * patterns[load.pattern_id].self_weight_multiplier
            )
        else:
            original = loads[load.source_id]
            if original.kind != "uniform_frame":
                raise BackendError("RESULT_MAPPING_INVALID", "Invalid rigid-zone parent load")
            q = (
                np.array(original.value)
                if original.coordinate_system == "global"
                else R.T @ original.value
            )
        if not np.allclose(R @ q, load.values, rtol=1e-12, atol=1e-12):
            raise BackendError(
                "RESULT_MAPPING_INVALID", "Original eccentric beam line load changed"
            )
        g = e.rigid_ends
        for side, length in enumerate((g.definition.rigid_length_i, g.definition.rigid_length_j)):
            if length == 0:
                continue
            ref = g.physical_node_ids[side]
            centre = (np.array(g.centroid_coordinates[side]) + g.face_coordinates[side]) / 2
            force = q * length
            moment = np.cross(centre - nodes[ref].coordinates, force)
            expected_loads[load.source_id, nodes[ref].analysis_id] = (
                load.pattern_id,
                load.origin,
                {
                    index[ref, d]: float(v)
                    for d, v in zip(DOFS, np.r_[force, moment], strict=True)
                    if v != 0
                },
            )
    observed = {}
    for load in model.loads:
        if load.rigid_zone_parent is None:
            continue
        key = (load.rigid_zone_parent, load.target_analysis_id)
        if key in observed or key not in expected_loads:
            raise BackendError("RESULT_MAPPING_INVALID", "Extra/duplicate rigid-zone load")
        pattern, origin, values = expected_loads[key]
        actual = dict(load.nodal_values)
        if (
            load.kind != "nodal"
            or load.pattern_id != pattern
            or load.origin != origin
            or set(actual) != set(values)
            or any(not np.isclose(actual[i], v, rtol=1e-12, atol=1e-12) for i, v in values.items())
        ):
            raise BackendError(
                "RESULT_MAPPING_INVALID", "Rigid-zone resultant differs from source load"
            )
        observed[key] = True
    if set(observed) != set(expected_loads):
        raise BackendError("RESULT_MAPPING_INVALID", "Missing rigid-zone load")
    if len(expected) != len(reduction.equations):
        raise BackendError("RESULT_MAPPING_INVALID", "Missing/extra spatial source equation")
    rows = []
    cols = []
    matrix_values: list[float] = []
    rhs = []
    for j, (cid, kind, node, equation_dof, row, value) in enumerate(expected):
        e = reduction.equations[j]
        if (e.constraint_id, e.kind, e.node_id, e.dof) != (cid, kind, node, equation_dof):
            raise BackendError("RESULT_MAPPING_INVALID", "Spatial equation identity changed")
        actual = {t.index: t.coefficient for t in e.terms}
        if (
            set(actual) != set(row)
            or any(not np.isclose(actual[i], v, rtol=1e-12, atol=1e-12) for i, v in row.items())
            or e.value != value
        ):
            raise BackendError("RESULT_MAPPING_INVALID", "Spatial source coefficients differ")
        for entry_index, v in row.items():
            rows.append(j)
            cols.append(entry_index)
            matrix_values.append(v)
        rhs.append(value)
    ndof = len(model.dof_map.entries)
    free_count = len(reduction.representatives)
    A = coo_matrix((matrix_values, (rows, cols)), shape=(len(expected), ndof)).tocsr()
    T = coo_matrix(
        (
            [t.coefficient for row in reduction.rows for t in row],
            (
                [i for i, row in enumerate(reduction.rows) for _ in row],
                [t.column for row in reduction.rows for t in row],
            ),
        ),
        shape=(ndof, free_count),
    ).tocsr()
    if len(expected):
        s = np.array(
            [
                1 / reduction.rotation_length_scale if e.dof.startswith("R") else 1.0
                for e in model.dof_map.entries
            ]
        )
        row_scale = 1 / np.asarray(abs(A @ diags(s)).max(axis=1).toarray()).ravel()
        pivot = (
            diags(row_scale) @ A[:, list(reduction.pivots)] @ diags(s[list(reduction.pivots)])
        ).tocsc()
        try:
            splu(pivot)
        except RuntimeError as exc:
            raise BackendError(
                "RESULT_MAPPING_INVALID", "Dependent spatial reference equations"
            ) from exc
        zero = (diags(row_scale) @ A @ T @ diags(s[list(reduction.representatives)])).tocoo()
        error = float(np.max(np.abs(zero.data), initial=0))
        metric(
            "spatial_affine_homogeneous",
            error,
            1.0,
            "relative",
            0.0,
            None,
            "independent source A*T=0",
        )
        metric(
            "spatial_affine_offset",
            float(np.max(abs(row_scale * (A @ np.array(reduction.offsets) - rhs)), initial=0)),
            1.0,
            "relative",
            1e-12,
            None,
            "independent source A*u0=b",
        )
    return A, T


def check_case(
    model: Any, data: Any, A: Any, u: Any, residual: Any, column: int, metric: Any, policy: Any
) -> tuple[Any, Any]:
    reduction = model.spatial_reduction
    record = data.connection_cases[column]
    case = record.case_id
    multipliers = np.array(record.multipliers)
    support = np.asarray(A[: reduction.support_count].T @ multipliers[: reduction.support_count])
    action = np.asarray(A[reduction.support_count :].T @ multipliers[reduction.support_count :])
    compatibility = np.asarray(A @ u) - np.array([e.value for e in reduction.equations])
    for j, e in enumerate(reduction.equations):
        rotation = e.dof.startswith("R")
        metric(
            "spatial_compatibility_" + ("rotation" if rotation else "translation"),
            abs(float(compatibility[j])),
            max(float(np.max(abs(u), initial=0)), 1e-12),
            "rad" if rotation else "m",
            policy.rotation_absolute if rotation else policy.translation_absolute,
            case,
            "independent rigid kinematics",
        )
    for rotational, unit, floor in (
        (False, "N", policy.force_absolute),
        (True, "N*m", policy.moment_absolute),
    ):
        indices = [e.index for e in model.dof_map.entries if e.dof.startswith("R") == rotational]
        for name, actual, expected in (
            ("spatial_original_equilibrium", residual, support + action),
            ("spatial_support_reactions", np.array(record.support_reactions), support),
            ("spatial_constraint_actions", np.array(record.constraint_actions), action),
        ):
            metric(
                name + ("_moment" if rotational else "_force"),
                float(np.max(abs((actual - expected)[indices]), initial=0)),
                float(np.max(abs(expected[indices]), initial=0)),
                unit,
                floor,
                case,
                "source A.T*lambda with separate supports",
            )
    metric(
        "spatial_constraint_work",
        abs(float(u @ action)),
        max(abs(float(u @ residual)), 1.0),
        "J",
        policy.energy_absolute,
        case,
        "homogeneous MPC work is zero",
    )
    return support, action
