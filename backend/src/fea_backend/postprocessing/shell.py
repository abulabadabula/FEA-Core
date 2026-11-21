"""Independent shell/beam operator reconstruction and numerical quality checks.

Does not import the shell/beam solvers, their B matrices, stiffness, loading or
condensation functions, and never solves for a displacement. Geometry, exact
rectangular interpolation and strain energy are reconstructed from frozen data.
"""

from typing import Any

import numpy as np
from scipy.sparse import coo_matrix, csr_matrix

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import Dof, SurfaceSection
from fea_backend.domain.results import QualityMetric, QualityPolicy, QualityReport
from fea_backend.domain.shell_results import ShellRawData
from fea_backend.errors import BackendError
from fea_backend.postprocessing import planar_surface_reference as mapped
from fea_backend.postprocessing import surface_reference as surface
from fea_backend.postprocessing.inputs import member_views_from_members, pattern_factors
from fea_backend.postprocessing.recovery import MemberView, recover

DOFS: tuple[Dof, ...] = ("UX", "UY", "UZ", "RX", "RY", "RZ")


def interpolation(
    a: float, b: float, x: float, y: float, formulation: str = "mindlin_mitc4"
) -> tuple[Any, ...]:
    sx = np.array([-1.0, 1.0, 1.0, -1.0])
    sy = np.array([-1.0, -1.0, 1.0, 1.0])
    n = (1 + sx * x) * (1 + sy * y) / 4
    dx = sx * (1 + sy * y) / (2 * a)
    dy = sy * (1 + sx * x) / (2 * b)
    membrane = np.zeros((3, 24))
    bend = np.zeros((3, 24))
    shear = np.zeros((2, 24))
    membrane[0, 0::6] = dx
    membrane[1, 1::6] = dy
    membrane[2, 0::6] = dy
    membrane[2, 1::6] = dx
    bend[0, 4::6] = dx
    bend[1, 3::6] = -dy
    bend[2, 4::6] = dy
    bend[2, 3::6] = -dx
    # For a rectangle, interpolate the two opposite edge-midpoint shear rows.
    # Written explicitly rather than calling the element's tying-point routine.
    shear[0, 2::6] = sx * (1 + sy * y) / (2 * a)
    shear[0, 4::6] = (1 + sy * y) / 4
    shear[1, 2::6] = sy * (1 + sx * x) / (2 * b)
    shear[1, 3::6] = -(1 + sx * x) / 4
    if formulation == "q4_membrane":
        return n, membrane, np.zeros_like(bend), np.zeros_like(shear)
    if formulation in surface.THIN:
        return (
            n,
            membrane if formulation == "q4_adini" else np.zeros_like(membrane),
            surface.curvature(a, b, x, y),
            np.zeros_like(shear),
        )
    return n, membrane, bend, shear


def shell_reference(model: AnalysisModel, e: Any) -> tuple[Any, ...]:
    section = e.section
    assert isinstance(section, SurfaceSection)
    material = next(m for m in model.materials if m.id == section.material_id)
    assert material.nu is not None
    points = np.array([model.nodes[i].coordinates for i in e.node_indices])
    R = np.asarray(e.local_axes)
    local = (points - points[0]) @ R.T
    count = len(points)
    a, b = float(np.ptp(local[:, 0])), float(np.ptp(local[:, 1]))
    if min(a, b) <= 0 or not np.allclose(local[:, 2], 0, rtol=0, atol=1e-12):
        raise BackendError("RESULT_MAPPING_INVALID", "Shell reference geometry differs")
    if not np.allclose(R @ R.T, np.eye(3), rtol=0, atol=2e-12) or np.linalg.det(R) < 0:
        raise BackendError("RESULT_MAPPING_INVALID", "Shell reference axes differ")
    t, E, nu = section.thickness, material.E, material.nu
    D = E / (1 - nu**2) * np.array([[1, nu, 0], [nu, 1, 0], [0, 0, (1 - nu) / 2]])
    A, B, S = t * D, t**3 / 12 * D, 5 * E * t / (12 * (1 + nu)) * np.eye(2)
    if e.stiffness_modifiers is not None:
        from fea_backend.domain.models import SurfaceStiffnessModifiers

        factors = e.stiffness_modifiers
        if not isinstance(factors, SurfaceStiffnessModifiers):
            raise BackendError("RESULT_MAPPING_INVALID", "Surface modifier metadata differs")
        # Reconstruct each entry independently from the documented energy convention.
        membrane_factors = (factors.membrane_x, factors.membrane_y, factors.membrane_xy)
        bending_factors = (factors.bending_x, factors.bending_y, factors.bending_xy)
        for i in range(3):
            for j in range(3):
                A[i, j] *= (membrane_factors[i] * membrane_factors[j]) ** 0.5
                B[i, j] *= (bending_factors[i] * bending_factors[j]) ** 0.5
        S[0, 0] *= factors.shear_xz
        S[1, 1] *= factors.shear_yz
    slots = [DOFS.index(model.dof_map.entries[i].dof) for i in e.dof_indices]
    per_node = len(e.dof_indices) // count
    columns = [6 * (i // per_node) + s for i, s in enumerate(slots)]
    T = np.kron(np.eye(2 * count), R)[:, columns]
    original = np.zeros((6 * count, 6 * count))
    from fea_backend.preprocessing.shell_geometry import surface_formulation

    formulation = surface_formulation(e.formulation, count)
    if formulation in {"q4_membrane", "cst_membrane"}:
        B, S = np.zeros_like(B), np.zeros_like(S)
    elif formulation in surface.THIN:
        if count != 4 or not np.allclose(
            local, np.asarray([[0, 0, 0], [a, 0, 0], [a, b, 0], [0, b, 0]]), rtol=1e-12, atol=1e-12
        ):
            raise BackendError("RESULT_MAPPING_INVALID", "Adini reference requires a rectangle")
        S = np.zeros_like(S)
        if formulation == "kirchhoff_adini":
            A = np.zeros_like(A)
    for x, y, weight in surface.quadrature(formulation):
        _, m, k, s, measure = point_operators(a, b, local[:, :2], x, y, formulation)
        original += (m.T @ A @ m + k.T @ B @ k + s.T @ S @ s) * measure * weight
    return T, original, A, B, S, a, b, points, local[:, :2]


def point_operators(
    a: float, b: float, local: Any, x: float, y: float, formulation: str
) -> tuple[Any, ...]:
    if formulation in surface.THIN:
        return (*interpolation(a, b, x, y, formulation), a * b / 4)
    return mapped.operators(local, formulation, x, y)


def beam_reference(view: MemberView) -> tuple[Any, Any]:
    L = view.length
    K = np.zeros((12, 12))
    f = np.zeros(12)
    points, weights = np.polynomial.legendre.leggauss(3)
    if view.GAy is not None:
        from fea_backend.postprocessing.shear_reference import reference

        K, f = reference(view)
        points, weights = np.zeros(0), np.zeros(0)
    for x, w in zip(points, weights, strict=True):
        t = (x + 1) / 2
        B = np.zeros((4, 12))
        B[0, [0, 6]] = [-1 / L, 1 / L]
        B[1, [3, 9]] = [-1 / L, 1 / L]
        dd = np.array(
            [(-6 + 12 * t) / L**2, (-4 + 6 * t) / L, (6 - 12 * t) / L**2, (-2 + 6 * t) / L]
        )
        B[2, [1, 5, 7, 11]] = dd
        B[3, [2, 4, 8, 10]] = dd * [1, -1, 1, -1]
        K += B.T @ np.diag([view.EA, view.GJ, view.EIz, view.EIy]) @ B * L * w / 2
        h = np.array(
            [
                1 - 3 * t * t + 2 * t**3,
                L * (t - 2 * t * t + t**3),
                3 * t * t - 2 * t**3,
                L * (-t * t + t**3),
            ]
        )
        N = np.zeros((3, 12))
        N[0, [0, 6]] = [1 - t, t]
        N[1, [1, 5, 7, 11]] = h
        N[2, [2, 4, 8, 10]] = h * [1, -1, 1, -1]
        f += N.T @ view.q * L * w / 2
    released = [DOFS.index(d) for d in view.release_i] + [6 + DOFS.index(d) for d in view.release_j]
    if released:
        retained = [i for i in range(12) if i not in released]
        result = np.zeros_like(K)
        load = np.zeros_like(f)
        rr = np.ix_(released, released)
        ar = np.ix_(retained, released)
        ra = np.ix_(released, retained)
        result[np.ix_(retained, retained)] = K[np.ix_(retained, retained)] - K[
            ar
        ] @ np.linalg.solve(K[rr], K[ra])
        load[retained] = f[retained] - K[ar] @ np.linalg.solve(K[rr], f[released])
        for pair, slots in (
            ({4, 10}, [2, 4, 8, 10]),
            ({5, 11}, [1, 5, 7, 11]),
            ({3}, [3, 9]),
            ({9}, [3, 9]),
        ):
            if pair <= set(released):
                result[slots, :] = 0
                result[:, slots] = 0
        return result, load
    return K, f


def check(
    model: AnalysisModel, data: ShellRawData, policy: QualityPolicy
) -> tuple[QualityReport, tuple[MemberView, ...]]:
    factors = pattern_factors(model)
    views = member_views_from_members(
        data.submembers, model, raw_sign_convention="native-positive-x-cut/1"
    )
    nodes = {n.source_id: n for n in model.nodes}
    lookup = {(e.node_id, e.dof): e.index for e in model.dof_map.entries}
    shellmap = {s.entity_id: s for s in data.shells}
    expected = {e.source_id for e in model.elements if e.kind in {"shell3", "shell4"}}
    if set(shellmap) != expected:
        raise BackendError("RESULT_MAPPING_INVALID", "Missing or extra shell source result")
    matrices = []
    rows: list[int] = []
    cols: list[int] = []
    references = {}
    n = len(model.dof_map.entries)
    for e in model.elements:
        if e.kind not in {"shell3", "shell4"}:
            continue
        item = shellmap[e.source_id]
        if (
            item.analysis_id != e.analysis_id
            or item.local_axes != e.local_axes
            or item.node_ids != tuple(model.nodes[i].source_id for i in e.node_indices)
        ):
            raise BackendError("RESULT_MAPPING_INVALID", "Shell identity/axes changed")
        from fea_backend.preprocessing.shell_geometry import surface_formulation

        if item.formulation != surface_formulation(e.formulation, len(e.node_indices)):
            raise BackendError("RESULT_MAPPING_INVALID", "Surface formulation changed")
        T, K, A, B, S, a, b, coordinates, local = shell_reference(model, e)
        references[e.source_id] = (T, K, A, B, S, a, b, coordinates, local)
        rows.extend(np.repeat(e.dof_indices, len(e.dof_indices)))
        cols.extend(np.tile(e.dof_indices, len(e.dof_indices)))
        matrices.extend((T.T @ K @ T).ravel())
    for v in (v for v in views if v.case_id == data.cases[0].case_id):
        K, _ = beam_reference(v)
        T = np.kron(np.eye(4), np.asarray(v.axes))
        indices = [lookup[node, d] for node in v.node_ids for d in DOFS]
        rows.extend(np.repeat(indices, 12))
        cols.extend(np.tile(indices, 12))
        matrices.extend((T.T @ K @ T).ravel())
    reference = coo_matrix((matrices, (rows, cols)), shape=(n, n)).tocsr()
    actual = csr_matrix(
        (data.stiffness.data, data.stiffness.indices, data.stiffness.indptr), shape=(n, n)
    )
    metrics: dict[tuple[str, str | None], QualityMetric] = {}

    def maximum(value: Any) -> float:
        return float(np.max(np.abs(value), initial=0))

    def metric(
        name: str, error: float, scale: float, unit: str, floor: float, case: str | None, basis: str
    ) -> None:
        warning = floor + policy.warning_relative * scale
        failure = floor + policy.failure_relative * scale
        measured = QualityMetric.model_validate(
            dict(
                name=name,
                error=error,
                scale=scale,
                unit=unit,
                warning_limit=warning,
                failure_limit=failure,
                case_id=case,
                basis=basis,
                status="failed" if error > failure else "warning" if error > warning else "passed",
            )
        )
        key = (name, case)
        old = metrics.get(key)
        rank = {"passed": 0, "warning": 1, "failed": 2}
        if old is None or (
            rank[measured.status],
            measured.error / max(measured.failure_limit, 1e-300),
        ) > (rank[old.status], old.error / max(old.failure_limit, 1e-300)):
            metrics[key] = (
                measured  # Worst normalized check; bounded report size, no hidden failures.
            )

    difference = (actual - reference).tocoo()
    diagonal = np.maximum(reference.diagonal(), 0)
    scales = np.sqrt(diagonal[difference.row] * diagonal[difference.col])
    normalized = np.divide(
        np.abs(difference.data),
        scales,
        out=np.where(difference.data != 0, 1.0, 0.0),
        where=scales > 0,
    )
    metric(
        "independent_shell_beam_stiffness",
        maximum(normalized),
        1.0,
        "relative",
        0.0,
        None,
        "independently integrated membrane, curvature, edge-tied shear and beam strain energy",
    )
    translation = [e.index for e in model.dof_map.entries if e.dof.startswith("U")]
    rotation = [e.index for e in model.dof_map.entries if e.dof.startswith("R")]
    free, fixed = list(model.dof_map.free_indices), list(model.dof_map.constrained_indices)
    origin = np.asarray(model.nodes[0].coordinates)

    def resultant(vector: Any) -> Any:
        result = np.zeros(6)
        for entry in model.dof_map.entries:
            s = DOFS.index(entry.dof)
            result[s] += vector[entry.index]
            if s < 3:
                force = np.zeros(3)
                force[s] = vector[entry.index]
                result[3:] += np.cross(np.asarray(nodes[entry.node_id].coordinates) - origin, force)
        return result

    elements = {e.analysis_id: e for e in model.elements}
    connection = None
    if model.spatial_reduction is not None:
        from fea_backend.postprocessing.spatial_connections import prepare

        connection = prepare(model, data, metric, policy)
    for column, case in enumerate(data.cases):
        u, f, r = map(np.asarray, (case.displacements, case.applied_loads, case.reactions))
        expected_f = np.zeros(n)
        shell_loads = {key: np.zeros(6 * len(shellmap[key].node_ids)) for key in expected}
        for load in model.loads:
            factor = factors[case.case_id].get(load.pattern_id, 0)
            if load.kind == "nodal":
                for index, value in load.nodal_values:
                    expected_f[index] += value * factor
            elif load.kind == "surface_traction":
                e = elements[load.target_analysis_id]
                T, _, _, _, _, a, b, _, local = references[e.source_id]
                traction = np.asarray(load.values) * factor
                if load.coordinate_system == "global":
                    traction = np.asarray(e.local_axes) @ traction
                formulation = shellmap[e.source_id].formulation
                unsupported = (
                    traction[2:]
                    if formulation in {"q4_membrane", "cst_membrane"}
                    else (traction[:2] if formulation == "kirchhoff_adini" else np.zeros(0))
                )
                if np.max(np.abs(unsupported), initial=0) > 1e-12 * max(
                    float(np.max(np.abs(traction), initial=0)), 1e-300
                ):
                    raise BackendError("RESULT_MAPPING_INVALID", "Inapplicable surface load")
                load_local = (
                    surface.uniform_load(formulation, a, b, traction)
                    if formulation in surface.THIN
                    else mapped.uniform_load(local, formulation, traction)
                )
                shell_loads[e.source_id] += load_local
                expected_f[list(e.dof_indices)] += T.T @ load_local
        case_views = [v for v in views if v.case_id == case.case_id]
        for v in case_views:
            K, fbeam = beam_reference(v)
            T = np.kron(np.eye(4), np.asarray(v.axes))
            indices = [lookup[node, d] for node in v.node_ids for d in DOFS]
            expected_f[indices] += T.T @ fbeam
            joint = T @ u[indices]
            if v.GAy is not None and v.GAz is not None:
                for end, x, released in ((0, 0.0, v.release_i), (1, v.length, v.release_j)):
                    recovered_end = recover(v, x)
                    retained_rotations = [
                        j for j, dof in enumerate(DOFS[3:]) if dof not in released
                    ]
                    metric(
                        "timoshenko_section_rotation",
                        maximum(
                            (recovered_end.rotation - v.d[6 * end + 3 : 6 * end + 6])[
                                retained_rotations
                            ]
                        ),
                        maximum(v.d[3:6]),
                        "rad",
                        policy.rotation_absolute,
                        case.case_id,
                        "section rotations differ from displacement slopes by transverse shear",
                    )
                integral, distributed_work = 0.0, 0.0
                gauss, weights = np.polynomial.legendre.leggauss(3)
                for gauss_node, energy_weight in zip(gauss, weights, strict=True):
                    integration_x = float((gauss_node + 1) * v.length / 2)
                    field = recover(v, integration_x)
                    integral += (
                        float(
                            field.force[0] ** 2 / v.EA
                            + field.force[1] ** 2 / v.GAy
                            + field.force[2] ** 2 / v.GAz
                            + field.moment[0] ** 2 / v.GJ
                            + field.moment[1] ** 2 / v.EIy
                            + field.moment[2] ** 2 / v.EIz
                        )
                        * energy_weight
                        * v.length
                        / 2
                    )
                    distributed_work += (
                        float(v.q @ field.translation) * energy_weight * v.length / 2
                    )
                work = float(v.actions @ v.d) + distributed_work
                metric(
                    "timoshenko_continuous_energy",
                    abs(integral - work),
                    max(abs(integral), abs(work)),
                    "J",
                    policy.energy_absolute,
                    case.case_id,
                    "integrated elastic compliance equals end and distributed work",
                )
            for slots, unit, floor, label in (
                ([0, 1, 2, 6, 7, 8], "N", policy.force_absolute, "force"),
                ([3, 4, 5, 9, 10, 11], "N*m", policy.moment_absolute, "moment"),
            ):
                metric(
                    "beam_end_" + label,
                    maximum((v.actions - (K @ v.d - fbeam))[slots]),
                    maximum(v.actions[slots]),
                    unit,
                    floor,
                    case.case_id,
                    "independent released beam actions",
                )
                displacement_unit = "m" if label == "force" else "rad"
                displacement_floor = (
                    policy.translation_absolute if label == "force" else policy.rotation_absolute
                )
                metric(
                    "beam_joint_" + label,
                    maximum((v.d - joint)[slots]),
                    maximum(joint[slots]),
                    displacement_unit,
                    displacement_floor,
                    case.case_id,
                    "original global joint DOFs transformed to beam axes",
                )
            for obs in v.observations:
                if any(item is None for item in (*obs.translation, *obs.force, *obs.moment)):
                    raise BackendError(
                        "RESULT_INPUT_INVALID", "Spatial member observation is incomplete"
                    )
                recovered = recover(v, obs.x)
                metric(
                    "beam_field_translation",
                    maximum(recovered.translation - np.asarray(obs.translation, dtype=np.float64)),
                    maximum(recovered.translation),
                    "m",
                    policy.translation_absolute,
                    case.case_id,
                    "independent shared EB field",
                )
                metric(
                    "beam_field_force",
                    maximum(recovered.force - np.asarray(obs.force, dtype=np.float64)),
                    maximum(recovered.force),
                    "N",
                    policy.force_absolute,
                    case.case_id,
                    "positive-x traction",
                )
                metric(
                    "beam_field_moment",
                    maximum(recovered.moment - np.asarray(obs.moment, dtype=np.float64)),
                    maximum(recovered.moment),
                    "N*m",
                    policy.moment_absolute,
                    case.case_id,
                    "positive-x moment",
                )
        for e in (e for e in model.elements if e.kind in {"shell3", "shell4"}):
            T, K, A, B, S, a, b, coordinates, local = references[e.source_id]
            shell_case = shellmap[e.source_id].cases[column]
            d = T @ u[list(e.dof_indices)]
            action = K @ d - shell_loads[e.source_id]
            for slots, unit, floor, label in (
                (
                    [6 * i + j for i in range(len(e.node_indices)) for j in range(3)],
                    "N",
                    policy.force_absolute,
                    "force",
                ),
                (
                    [6 * i + j for i in range(len(e.node_indices)) for j in range(3, 6)],
                    "N*m",
                    policy.moment_absolute,
                    "moment",
                ),
            ):
                metric(
                    "shell_end_" + label,
                    maximum((action - shell_case.end_actions)[slots]),
                    maximum(action[slots]),
                    unit,
                    floor,
                    case.case_id,
                    "independently integrated nodal actions",
                )
                metric(
                    "shell_joint_" + label,
                    maximum((d - shell_case.local_displacements)[slots]),
                    maximum(d[slots]),
                    "m" if label == "force" else "rad",
                    policy.translation_absolute if label == "force" else policy.rotation_absolute,
                    case.case_id,
                    "original joint DOFs transformed to shell axes",
                )
            t = e.section.thickness if isinstance(e.section, SurfaceSection) else 0
            formulation = shellmap[e.source_id].formulation
            for point, (x, y, weight) in zip(
                shell_case.points, surface.quadrature(formulation), strict=True
            ):
                N, Bm, Bb, Bs, measure = point_operators(a, b, local, x, y, formulation)
                if (
                    not np.allclose(point.natural_coordinates, (x, y), rtol=0, atol=1e-14)
                    or not np.allclose(point.coordinates, N @ coordinates, rtol=1e-12, atol=1e-12)
                    or not np.isclose(
                        point.integration_measure, measure * weight, rtol=1e-12, atol=0
                    )
                ):
                    raise BackendError(
                        "RESULT_MAPPING_INVALID", "Shell Gauss position/weight changed"
                    )
                strain, curvature, shear = Bm @ d, Bb @ d, Bs @ d
                force, moment, Q = A @ strain, B @ curvature, S @ shear
                if formulation in surface.THIN:
                    Q = surface.equilibrium_shear(B, a, b, x, y) @ d
                for name, observed, expected_value, unit, floor, multiplier in (
                    ("membrane_strain", point.membrane_strain, strain, "relative", 1e-12, 1.0),
                    ("curvature", point.curvature, curvature, "relative", 1e-12, max(a, b)),
                    ("shear_strain", point.shear_strain, shear, "relative", 1e-12, 1.0),
                    (
                        "membrane_force",
                        point.membrane_force,
                        force,
                        "N",
                        policy.force_absolute,
                        max(a, b),
                    ),
                    (
                        "bending_moment",
                        point.bending_moment,
                        moment,
                        "N*m",
                        policy.moment_absolute,
                        max(a, b),
                    ),
                    ("shear_force", point.shear_force, Q, "N", policy.force_absolute, max(a, b)),
                    (
                        "top_stress",
                        point.top_stress,
                        force / t + 6 * moment / t**2,
                        "N",
                        policy.force_absolute,
                        t * max(a, b),
                    ),
                    (
                        "bottom_stress",
                        point.bottom_stress,
                        force / t - 6 * moment / t**2,
                        "N",
                        policy.force_absolute,
                        t * max(a, b),
                    ),
                ):
                    metric(
                        "shell_" + name,
                        maximum(np.asarray(observed) - expected_value) * multiplier,
                        maximum(expected_value) * multiplier,
                        unit,
                        floor,
                        case.case_id,
                        "independent local Gauss constitutive recovery",
                    )
        internal = np.asarray(reference @ u)
        residual = internal - expected_f
        supports = np.zeros(n)
        supports[fixed] = r[fixed]
        actions = np.zeros(n)
        if connection is not None:
            from fea_backend.postprocessing.spatial_connections import check_case

            supports, actions = check_case(
                model, data, connection[0], u, residual, column, metric, policy
            )
        for group, unit, floor, name in (
            (translation, "N", policy.force_absolute, "force"),
            (rotation, "N*m", policy.moment_absolute, "moment"),
        ):
            scale = max(maximum(expected_f[group]), maximum(internal[group]), maximum(r[group]))
            metric(
                "independent_load_" + name,
                maximum((f - expected_f)[group]),
                scale,
                unit,
                floor,
                case.case_id,
                "independent consistent physical loads",
            )
            active_free = [i for i in group if i in free]
            metric(
                "free_residual_" + name,
                maximum((residual - actions)[active_free]),
                scale,
                unit,
                floor,
                case.case_id,
                "independent K*u-f",
            )
            metric(
                "reported_reaction_" + name,
                maximum((residual - r)[group]),
                scale,
                unit,
                floor,
                case.case_id,
                "independent reaction vector",
            )
        balance = resultant(expected_f + supports)
        force_scale = float(
            np.sum(np.abs(expected_f[translation])) + np.sum(np.abs(supports[translation]))
        )
        length_scale = max(
            (float(np.linalg.norm(np.asarray(node.coordinates) - origin)) for node in model.nodes),
            default=1.0,
        )
        moment_scale = force_scale * length_scale + float(
            np.sum(np.abs(expected_f[rotation])) + np.sum(np.abs(supports[rotation]))
        )
        metric(
            "global_force_balance",
            maximum(balance[:3]),
            force_scale,
            "N",
            policy.force_absolute,
            case.case_id,
            "physical load and support resultant",
        )
        metric(
            "global_moment_balance",
            maximum(balance[3:]),
            moment_scale,
            "N*m",
            policy.moment_absolute,
            case.case_id,
            "physical moment and geometric lever arms",
        )
        for group, unit, floor in (
            (translation, "m", policy.translation_absolute),
            (rotation, "rad", policy.rotation_absolute),
        ):
            idx = [i for i in fixed if i in group]
            prescribed = np.array([model.dof_map.entries[i].prescribed_value for i in idx])
            metric(
                "prescribed_" + unit,
                maximum(u[idx] - prescribed),
                maximum(u[group]),
                unit,
                floor,
                case.case_id,
                "actual prescribed boundary",
            )
        energy = float(u @ internal)
        work = float(u @ (expected_f + supports))
        metric(
            "independent_nodal_energy",
            abs(energy - work),
            max(abs(energy), abs(work)),
            "J",
            policy.energy_absolute,
            case.case_id,
            "uKu=u*f+u_c*r_c",
        )
        metric(
            "nonnegative_nodal_energy",
            max(0.0, -energy / 2),
            abs(energy / 2),
            "J",
            policy.energy_absolute,
            case.case_id,
            "discrete strain energy",
        )
    values = tuple(metrics.values())
    status = (
        "failed"
        if any(m.status == "failed" for m in values)
        else "warning"
        if any(m.status == "warning" for m in values)
        else "passed"
    )
    return QualityReport(
        policy=policy, status=status, metrics=values, equilibrium_origin=tuple(origin)
    ), views
