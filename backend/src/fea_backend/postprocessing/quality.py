"""Independent dimensional static checks against compiled physical loads and raw K/u/f."""

from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import Dof
from fea_backend.domain.numerics import SparseMatrix
from fea_backend.domain.results import QualityMetric, QualityPolicy, QualityReport
from fea_backend.postprocessing.recovery import Array, MemberView, recover

DOFS: tuple[Dof, ...] = ("UX", "UY", "UZ", "RX", "RY", "RZ")


@dataclass(frozen=True)
class CaseVectors:
    id: str
    u: Array
    f: Array
    r: Array


def physical_resultant(model: AnalysisModel, factors: dict[str, float], origin: Array) -> Array:
    result = np.zeros(6, dtype=np.float64)
    nodes = {n.source_id: np.asarray(n.coordinates) - origin for n in model.nodes}
    elements = {e.analysis_id: e for e in model.elements}
    for load in model.loads:
        factor = factors.get(load.pattern_id, 0.0)
        if load.kind == "nodal":
            for index, value in load.nodal_values:
                entry = model.dof_map.entries[index]
                slot = DOFS.index(entry.dof)
                result[slot] += value * factor
                if slot < 3:
                    force = np.zeros(3)
                    force[slot] = value * factor
                    result[3:] += np.cross(nodes[entry.node_id], force)
        elif load.kind == "uniform_frame":
            element = elements[load.target_analysis_id]
            a, b = (np.asarray(model.nodes[i].coordinates) - origin for i in element.node_indices)
            force = (
                np.asarray(element.local_axes).T
                @ np.asarray(load.values)
                * element.measure
                * factor
            )
            result[:3] += force
            result[3:] += np.cross((a + b) / 2, force)
    return result


def check_quality(
    model: AnalysisModel,
    stiffness: SparseMatrix,
    cases: tuple[CaseVectors, ...],
    views: tuple[MemberView, ...],
    factors: dict[str, dict[str, float]],
    policy: QualityPolicy,
    require_samples: bool,
    constraint_actions: dict[str, Array] | None = None,
) -> QualityReport:
    k = csr_matrix(
        (stiffness.data, stiffness.indices, stiffness.indptr),
        shape=(stiffness.size, stiffness.size),
    )
    origin = np.asarray(model.nodes[0].coordinates, dtype=np.float64)
    positions = {n.source_id: np.asarray(n.coordinates) - origin for n in model.nodes}
    dof_lookup = {(e.node_id, e.dof): e.index for e in model.dof_map.entries}
    translations = [e.index for e in model.dof_map.entries if e.dof.startswith("U")]
    rotations = [e.index for e in model.dof_map.entries if e.dof.startswith("R")]
    free, fixed = set(model.dof_map.free_indices), set(model.dof_map.constrained_indices)
    metrics = []

    def maximum(value: Array) -> float:
        return float(np.max(np.abs(value), initial=0.0))

    def metric(
        name: str, error: float, scale: float, unit: str, floor: float, case: str | None, basis: str
    ) -> None:
        warning = floor + policy.warning_relative * scale
        failure = floor + policy.failure_relative * scale
        metrics.append(
            QualityMetric.model_validate(
                dict(
                    name=name,
                    case_id=case,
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
                    basis=basis,
                )
            )
        )

    difference = (k - k.T).tocoo()
    asymmetry = max(
        (
            abs(v) / (abs(float(k[i, j])) + abs(float(k[j, i])) + 1e-300)
            for i, j, v in zip(difference.row, difference.col, difference.data, strict=True)
        ),
        default=0.0,
    )
    metric(
        "stiffness_symmetry",
        float(asymmetry),
        1.0,
        "relative",
        0.0,
        None,
        "entrywise work-conjugate Kij/Kji ratio; no mixed-unit matrix norm",
    )

    def resultant(values: Array) -> Array:
        total = np.zeros(6, dtype=np.float64)
        for entry in model.dof_map.entries:
            slot = DOFS.index(entry.dof)
            total[slot] += values[entry.index]
            if slot < 3:
                force = np.zeros(3)
                force[slot] = values[entry.index]
                total[3:] += np.cross(positions[entry.node_id], force)
        return total

    for case in cases:
        extra = None if constraint_actions is None else constraint_actions[case.id]
        if extra is not None:
            case = CaseVectors(case.id, case.u, case.f + extra, case.r)
        calculated = np.asarray(k @ case.u - case.f)
        applied = physical_resultant(model, factors[case.id], origin)
        if extra is not None:
            applied += resultant(extra)
        supports = np.array([case.r[i] if i in fixed else 0.0 for i in range(k.shape[0])])
        balance = applied + resultant(supports)
        equivalent = resultant(case.f) - applied
        for group, unit, absolute in (
            (translations, "N", policy.force_absolute),
            (rotations, "N*m", policy.moment_absolute),
        ):
            scale = max(
                maximum(case.f[group]),
                maximum(calculated[group]),
                maximum(np.asarray(k @ case.u)[group]),
            )
            name = "force" if unit == "N" else "moment"
            metric(
                "free_residual_" + name,
                maximum(calculated[[i for i in group if i in free]]),
                scale,
                unit,
                absolute,
                case.id,
                "K*u-f on free DOFs",
            )
            metric(
                "reported_reaction_" + name,
                maximum((calculated - case.r)[group]),
                scale,
                unit,
                absolute,
                case.id,
                "raw reaction versus independently recomputed K*u-f",
            )
        force_scale = max(
            float(np.sum(np.abs(case.f[translations]))),
            float(np.sum(np.abs(supports[translations]))),
            maximum(applied[:3]),
        )
        length_scale = max((float(np.linalg.norm(v)) for v in positions.values()), default=1.0)
        moment_scale = max(
            force_scale * length_scale,
            maximum(applied[3:]),
            float(np.sum(np.abs(case.f[rotations]))),
            float(np.sum(np.abs(supports[rotations]))),
        )
        for index, unit, floor, scale, name in (
            (slice(0, 3), "N", policy.force_absolute, force_scale, "force"),
            (slice(3, 6), "N*m", policy.moment_absolute, moment_scale, "moment"),
        ):
            metric(
                "global_balance_" + name,
                maximum(balance[index]),
                scale,
                unit,
                floor,
                case.id,
                "compiled physical nodal/UDL/selfweight loads plus constrained reactions",
            )
            metric(
                "equivalent_load_" + name,
                maximum(equivalent[index]),
                scale,
                unit,
                floor,
                case.id,
                "consistent/condensed RHS resultant versus compiled physical loads",
            )
        for group, unit, floor, label in (
            (translations, "m", policy.translation_absolute, "translation"),
            (rotations, "rad", policy.rotation_absolute, "rotation"),
        ):
            errors = [
                abs(case.u[i] - float(model.dof_map.entries[i].prescribed_value or 0.0))
                for i in group
                if i in fixed
            ]
            metric(
                "prescribed_" + label,
                max(errors, default=0.0),
                maximum(case.u[group]),
                unit,
                floor,
                case.id,
                "specified boundary values; releases do not change joint constraints",
            )
        energy = float(case.u @ (k @ case.u))
        work = float(case.u @ case.f + case.u @ supports)
        metric(
            "nodal_energy_identity",
            abs(energy - work),
            max(abs(energy), abs(work)),
            "J",
            policy.energy_absolute,
            case.id,
            "condensed nodal uKu=u*f+u_c*r_c; excludes load bubbles",
        )
        metric(
            "nonnegative_nodal_energy",
            max(0.0, -energy / 2),
            abs(energy) / 2,
            "J",
            policy.energy_absolute,
            case.id,
            "discrete strain energy only; not a stability proof",
        )
        group_views = [m for m in views if m.case_id == case.id]
        coverage = {v.entity_id for v in group_views} == {e.source_id for e in model.elements}
        if require_samples:
            coverage = coverage and all(v.observations for v in group_views)
        metric(
            "member_coverage",
            0.0 if coverage else 1.0,
            0.0,
            "relative",
            0.0,
            case.id,
            "source members and requested samples must be present",
        )
        errors_by_kind = {name: 0.0 for name in ("force", "moment", "translation", "rotation")}
        for member in group_views:
            for end, node_id in ((0, member.node_ids[0]), (6, member.node_ids[1])):
                global_u = np.array(
                    [
                        case.u[dof_lookup[node_id, d]] if (node_id, d) in dof_lookup else 0.0
                        for d in DOFS
                    ]
                )
                rotation_matrix = np.asarray(member.axes)
                local_u = rotation_matrix @ global_u[:3]
                local_rotation = rotation_matrix @ global_u[3:]
                count = 2 if member.planar else 3
                errors_by_kind["translation"] = max(
                    errors_by_kind["translation"],
                    maximum(member.d[end : end + count] - local_u[:count]),
                )
                released = member.release_i if end == 0 else member.release_j
                for j in (
                    (2,) if member.planar and member.beam else () if member.planar else (0, 1, 2)
                ):
                    if DOFS[j + 3] not in released:
                        errors_by_kind["rotation"] = max(
                            errors_by_kind["rotation"],
                            abs(member.d[end + 3 + j] - local_rotation[j]),
                        )
            for observed in member.observations:
                actual = recover(member, observed.x)
                for label, expected, values in (
                    ("force", observed.force, actual.force),
                    ("moment", observed.moment, actual.moment),
                    ("translation", observed.translation, actual.translation),
                ):
                    errors_by_kind[label] = max(
                        errors_by_kind[label],
                        max(
                            (abs(v - values[j]) for j, v in enumerate(expected) if v is not None),
                            default=0,
                        ),
                    )
            for end, x in ((0, 0.0), (6, member.length)):
                actual = recover(member, x)
                sign = -1 if end == 0 else 1
                force_slots = (0, 1, 2) if not member.planar else (0, 1) if member.beam else (0,)
                moment_slots = (0, 1, 2) if not member.planar else (2,) if member.beam else ()
                for label, values, slots, offset in (
                    ("force", actual.force, force_slots, 0),
                    ("moment", actual.moment, moment_slots, 3),
                ):
                    errors_by_kind[label] = max(
                        errors_by_kind[label],
                        max(
                            (
                                abs(values[j] - sign * member.actions[end + offset + j])
                                for j in slots
                            ),
                            default=0,
                        ),
                    )
                count = 2 if member.planar else 3
                errors_by_kind["translation"] = max(
                    errors_by_kind["translation"],
                    maximum(actual.translation[:count] - member.d[end : end + count]),
                )
                released = member.release_i if end == 0 else member.release_j
                for j in moment_slots:
                    if DOFS[j + 3] not in released:
                        errors_by_kind["rotation"] = max(
                            errors_by_kind["rotation"],
                            abs(actual.rotation[j] - member.d[end + 3 + j]),
                        )
        for name, unit, floor, scale in (
            ("force", "N", policy.force_absolute, force_scale),
            ("moment", "N*m", policy.moment_absolute, moment_scale),
            ("translation", "m", policy.translation_absolute, maximum(case.u[translations])),
            ("rotation", "rad", policy.rotation_absolute, maximum(case.u[rotations])),
        ):
            metric(
                "member_recovery_" + name,
                float(errors_by_kind[name]),
                scale,
                unit,
                floor,
                case.id,
                "positive-x cut equilibrium/constitutive recovery versus raw samples/end actions",
            )
    status = (
        "failed"
        if any(m.status == "failed" for m in metrics)
        else ("warning" if any(m.status == "warning" for m in metrics) else "passed")
    )
    return QualityReport.model_validate(
        dict(policy=policy, status=status, metrics=tuple(metrics), equilibrium_origin=tuple(origin))
    )
