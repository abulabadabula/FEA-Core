"""Independent planar member contribution for offline mixed continuum checks.

Uses Gauss integration of axial/Hermite derivatives, never solver element operators.
Only small release blocks are solved; no global dense stiffness or factorization.
"""

from math import sqrt

import numpy as np
from scipy.sparse import coo_matrix, csr_matrix

from fea_backend.domain.compilation import CompiledLoad
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import Frame2DSection, Truss2DSection
from fea_backend.domain.plane import PlaneSolveRequest, PlaneSolveResult
from fea_backend.domain.results import QualityMetric, QualityPolicy
from fea_backend.errors import BackendError
from fea_backend.postprocessing.recovery import Array, MemberView, recover


def contributions(
    model: AnalysisModel,
    request: PlaneSolveRequest,
    raw: PlaneSolveResult,
    factors: dict[str, dict[str, float]],
    policy: QualityPolicy,
) -> tuple[csr_matrix, Array, Array, dict[str, float], tuple[QualityMetric, ...]]:
    elements = [e for e in model.elements if e.kind in {"frame2d", "truss2d"}]
    by_source = {m.entity_id: m for m in raw.members}
    if set(by_source) != {e.source_id for e in elements}:
        raise BackendError("RESULT_MAPPING_INVALID", "Missing, duplicate or unknown mixed member")
    n, count = len(model.dof_map.entries), len(raw.cases)
    force, physical = np.zeros((n, count)), np.zeros((3, count))
    energies = {c.case_id: 0.0 for c in raw.cases}
    rows: list[int] = []
    cols: list[int] = []
    values: list[float] = []
    errors: dict[tuple[str, str | None], float] = {}
    materials = {m.id: m for m in model.materials}
    origin = np.asarray(model.nodes[0].coordinates[:2])
    member_loads: dict[str, list[CompiledLoad]] = {}
    for load in model.loads:
        if load.kind == "uniform_frame":
            member_loads.setdefault(load.target_analysis_id, []).append(load)

    def check(
        name: str, observed: Array, expected: Array, floor: float, case: str | None = None
    ) -> None:
        if observed.shape != expected.shape:
            raise BackendError("RESULT_MAPPING_INVALID", "Mixed member observation shape differs")
        scale = max(float(np.max(np.abs(expected), initial=0)), floor, 1e-300)
        error = max(0.0, float(np.max(np.abs(observed - expected), initial=0)) - floor) / scale
        key = (name, case)
        errors[key] = max(errors.get(key, 0.0), error)

    def check_matrix(name: str, observed: Array, expected: Array) -> None:
        diagonal = np.abs(expected.diagonal())
        roots = np.sqrt(diagonal)
        scale = np.maximum(roots[:, None] * roots[None, :], 1e-300)
        key = (name, None)
        errors[key] = max(
            errors.get(key, 0.0), float(np.max(np.abs((observed - expected) / scale), initial=0))
        )

    for element in elements:
        member = by_source[element.source_id]
        section = element.section
        if not isinstance(section, (Frame2DSection, Truss2DSection)):
            raise BackendError("UNSUPPORTED_FEATURE", "Mixed checker requires planar EB/truss")
        beam = isinstance(section, Frame2DSection)
        width, size = (3, 6) if beam else (2, 4)
        a, b = (np.asarray(model.nodes[i].coordinates) for i in element.node_indices)
        length = float(np.linalg.norm(b - a))
        axes = np.asarray(element.local_axes)
        if (
            member.analysis_id != element.analysis_id
            or member.kind != element.kind
            or member.node_ids != tuple(model.nodes[i].source_id for i in element.node_indices)
            or member.releases_i != element.releases_i
            or member.releases_j != element.releases_j
            or any(len(c.samples) != request.member_stations for c in member.cases)
        ):
            raise BackendError(
                "RESULT_MAPPING_INVALID", "Mixed member identity/release/sample grid differs"
            )
        material = materials[section.material_id]
        EA = material.E * section.A
        EI = material.E * section.Iz if isinstance(section, Frame2DSection) else 0.0
        check(
            "mixed_member_geometry",
            np.asarray([member.length]),
            np.asarray([length]),
            policy.translation_absolute,
        )
        check("mixed_member_axes", np.asarray(member.local_axes), axes, 1e-12)
        check(
            "mixed_member_EA",
            np.asarray([member.axial_rigidity]),
            np.asarray([EA]),
            0.0,
        )
        if beam:
            if member.bending_rigidity is None:
                raise BackendError("RESULT_MAPPING_INVALID", "Beam rigidity missing")
            check("mixed_member_EI", np.asarray([member.bending_rigidity]), np.asarray([EI]), 0.0)
        elif member.bending_rigidity is not None:
            raise BackendError("RESULT_MAPPING_INVALID", "Truss must not claim bending rigidity")
        transform = np.zeros((size, size))
        rotation = np.eye(width)
        rotation[:2, :2] = axes[:2, :2]
        transform[:width, :width] = transform[width:, width:] = rotation
        original = np.zeros((size, size))
        axial = np.zeros(size)
        axial[0], axial[width] = -1 / length, 1 / length
        original += EA * length * np.outer(axial, axial)
        shape_integral = np.zeros((size, 2))
        for s in ((1 - 1 / sqrt(3)) / 2, (1 + 1 / sqrt(3)) / 2):
            shape_integral[0, 0] += (1 - s) * length / 2
            shape_integral[width, 0] += s * length / 2
            if beam:
                curvature = np.zeros(size)
                curvature[[1, 2, 4, 5]] = [
                    (12 * s - 6) / length**2,
                    (6 * s - 4) / length,
                    (6 - 12 * s) / length**2,
                    (6 * s - 2) / length,
                ]
                original += EI * length / 2 * np.outer(curvature, curvature)
                shape_integral[[1, 2, 4, 5], 1] += (
                    np.asarray(
                        [
                            1 - 3 * s * s + 2 * s**3,
                            length * (s - 2 * s * s + s**3),
                            3 * s * s - 2 * s**3,
                            length * (-s * s + s**3),
                        ]
                    )
                    * length
                    / 2
                )
        check_matrix(
            "mixed_member_original_stiffness", np.asarray(member.original_stiffness), original
        )
        released = ([2] if element.releases_i else []) + ([5] if element.releases_j else [])
        retained = [i for i in range(size) if i not in released]
        condensed = original.copy()
        if released:
            condensed[:] = 0
            condensed[np.ix_(retained, retained)] = original[np.ix_(retained, retained)] - original[
                np.ix_(retained, released)
            ] @ np.linalg.solve(
                original[np.ix_(released, released)], original[np.ix_(released, retained)]
            )
            if len(released) == 2:
                # Both EB bending rotations are free: the exact condensed bending block is zero.
                condensed[[1, 2, 4, 5], :] = 0
                condensed[:, [1, 2, 4, 5]] = 0
        global_k = transform.T @ condensed @ transform
        indices = list(element.dof_indices)
        for i, row in enumerate(indices):
            for j, col in enumerate(indices):
                if global_k[i, j] != 0:
                    rows.append(row)
                    cols.append(col)
                    values.append(float(global_k[i, j]))
        for column, (case, observation) in enumerate(zip(raw.cases, member.cases, strict=True)):
            q = np.zeros(2)
            for load in member_loads.get(element.analysis_id, ()):
                q += np.asarray(load.values[:2]) * factors[case.case_id].get(load.pattern_id, 0)
            if not beam and q[1] != 0:
                raise BackendError("UNSUPPORTED_FEATURE", "Transverse truss density is unsupported")
            consistent = shape_integral @ q
            effective = consistent.copy()
            local_u = transform @ np.asarray(case.displacements)[indices]
            if released:
                effective[:] = 0
                effective[retained] = consistent[retained] - original[
                    np.ix_(retained, released)
                ] @ np.linalg.solve(original[np.ix_(released, released)], consistent[released])
                local_u[released] = np.linalg.solve(
                    original[np.ix_(released, released)],
                    consistent[released] - original[np.ix_(released, retained)] @ local_u[retained],
                )
            actions = original @ local_u - consistent
            force[indices, column] += transform.T @ effective
            total = axes[:2, :2].T @ q * length
            center = (a[:2] - origin + b[:2] - origin) / 2
            physical[:, column] += [total[0], total[1], center[0] * total[1] - center[1] * total[0]]
            global_u = np.asarray(case.displacements)[indices]
            energies[case.case_id] += float(global_u @ global_k @ global_u)
            translations = [0, 1, 3, 4] if beam else [0, 1, 2, 3]
            rotations = [2, 5] if beam else []
            for name, actual, reference in (
                ("consistent_load", observation.consistent_loads, consistent),
                ("effective_load", observation.effective_loads, effective),
                ("end_actions", observation.end_actions, actions),
            ):
                check(
                    "mixed_member_" + name + "_force",
                    np.asarray(actual)[translations],
                    reference[translations],
                    policy.force_absolute,
                    case.case_id,
                )
                if rotations:
                    check(
                        "mixed_member_" + name + "_moment",
                        np.asarray(actual)[rotations],
                        reference[rotations],
                        policy.moment_absolute,
                        case.case_id,
                    )
            check(
                "mixed_member_translation",
                np.asarray(observation.local_displacements)[translations],
                local_u[translations],
                policy.translation_absolute,
                case.case_id,
            )
            if rotations:
                check(
                    "mixed_member_rotation",
                    np.asarray(observation.local_displacements)[rotations],
                    local_u[rotations],
                    policy.rotation_absolute,
                    case.case_id,
                )
            check(
                "mixed_member_density",
                np.asarray(observation.distributed),
                q,
                policy.force_absolute / length,
                case.case_id,
            )
            slots = [0, 1, 5, 6, 7, 11] if beam else [0, 1, 6, 7]
            d12, f12 = np.zeros(12), np.zeros(12)
            d12[slots], f12[slots] = local_u, actions
            view = MemberView(
                element.source_id,
                element.analysis_id,
                element.analysis_id,
                case.case_id,
                "frame2d" if beam else "truss2d",
                0,
                length,
                (float(a[0]), float(a[1]), float(a[2])),
                element.local_axes,
                member.node_ids,
                d12,
                f12,
                np.asarray([*q, 0]),
                section.A,
                EA,
                0,
                EI,
                0,
                element.releases_i,
                element.releases_j,
                (),
            )
            for fraction, sample in zip(
                np.linspace(0, 1, request.member_stations), observation.samples, strict=True
            ):
                x = float(fraction * length)
                expected = recover(view, x)
                check(
                    "mixed_member_sample_grid",
                    np.asarray([sample.x]),
                    np.asarray([x]),
                    policy.translation_absolute,
                    case.case_id,
                )
                check(
                    "mixed_member_sample_force",
                    np.asarray([sample.axial_force, sample.shear_force]),
                    np.asarray([expected.force[0], -expected.force[1] if beam else 0]),
                    policy.force_absolute,
                    case.case_id,
                )
                check(
                    "mixed_member_sample_moment",
                    np.asarray([sample.bending_moment]),
                    np.asarray([expected.moment[2] if beam else 0]),
                    policy.moment_absolute,
                    case.case_id,
                )
                check(
                    "mixed_member_sample_displacement",
                    np.asarray([sample.axial_displacement, sample.transverse_displacement]),
                    expected.translation[:2],
                    policy.translation_absolute,
                    case.case_id,
                )
    metrics = tuple(
        QualityMetric(
            name=name,
            case_id=case,
            unit="relative",
            error=error,
            scale=1,
            warning_limit=policy.warning_relative,
            failure_limit=policy.failure_relative,
            status="failed"
            if error > policy.failure_relative
            else "warning"
            if error > policy.warning_relative
            else "passed",
            basis="worst member-local relative excess after the dimensional policy floor; "
            "independent integrated EB/truss operators and released recovery",
        )
        for (name, case), error in errors.items()
    )
    return (
        coo_matrix((values, (rows, cols)), shape=(n, n)).tocsr(),
        force,
        physical,
        energies,
        metrics,
    )
