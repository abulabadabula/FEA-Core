"""Independent source-coordinate body kinematics, original-system and member checks."""

from pathlib import Path
from typing import Any

import numpy as np
from scipy.sparse import coo_matrix, csr_matrix

from fea_backend.domain.body_results import (
    BodyCheckResult,
    BodySolveRequest,
    BodySolveResult,
)
from fea_backend.domain.numerics import SparseMatrix
from fea_backend.domain.results import QualityMetric, QualityPolicy, QualityReport
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.affine_members import check_member_inputs
from fea_backend.postprocessing.equal import independent_member_system
from fea_backend.postprocessing.inputs import member_views_from_members
from fea_backend.postprocessing.quality import CaseVectors, check_quality
from fea_backend.solvers.native.body import compiled_request, implementation_hash, request_hash
from fea_backend.solvers.native.equal import sparse_data


def checker_hash() -> str:
    root = Path(__file__).resolve().parents[1]
    paths = (
        "postprocessing/body.py",
        "postprocessing/equal.py",
        "postprocessing/affine_members.py",
        "postprocessing/quality.py",
        "postprocessing/recovery.py",
        "postprocessing/inputs.py",
        "domain/body.py",
        "domain/body_results.py",
        "domain/results.py",
        "domain/contracts.py",
    )
    return digest(b"".join(p.encode() + b"\0" + (root / p).read_bytes() + b"\0" for p in paths))


def matrix(value: SparseMatrix) -> Any:
    return csr_matrix((value.data, value.indices, value.indptr), shape=(value.size, value.size))


def stiffness_error(actual: Any, expected: Any) -> float:
    diff = (actual - expected).tocoo()
    scale = np.sqrt(np.abs(expected.diagonal()))
    return float(
        max(
            (
                abs(v) / max(scale[i] * scale[j], abs(expected[i, j]), 1e-300)
                for i, j, v in zip(diff.row, diff.col, diff.data, strict=True)
            ),
            default=0.0,
        )
    )


def check_body(
    request: BodySolveRequest,
    result: BodySolveResult,
    policy: QualityPolicy | None = None,
) -> BodyCheckResult:
    request = BodySolveRequest.model_validate_json(request.model_dump_json())
    result = BodySolveResult.model_validate_json(result.model_dump_json())
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _check(request, result, policy or QualityPolicy())
    except (FloatingPointError, OverflowError, np.linalg.LinAlgError):
        raise BackendError(
            "NONFINITE_RESULT", "Unsafe independent body quality arithmetic"
        ) from None


def _check(
    request: BodySolveRequest, result: BodySolveResult, policy: QualityPolicy
) -> BodyCheckResult:
    model, cases = compiled_request(request)
    if (
        result.request_hash != request_hash(request)
        or result.implementation_hash != implementation_hash()
        or result.revision_hash != model.revision_hash
        or result.compiled_hash != model.compiled_hash
        or result.reduction != model.body_reduction
        or result.nodes != model.nodes
        or result.dof_map != model.dof_map
        or tuple(c.case_id for c in result.cases) != cases
    ):
        raise BackendError(
            "BODY_RESULT_MISMATCH", "Body raw differs from frozen input/code/mapping"
        )
    reference, physical, factors, originals = independent_member_system(model, cases)
    metrics: list[QualityMetric] = []

    def metric(
        name: str, error: float, scale: float, unit: str, floor: float, case: str | None, basis: str
    ) -> None:
        warning, failure = (
            floor + policy.warning_relative * scale,
            floor + policy.failure_relative * scale,
        )
        metrics.append(
            QualityMetric.model_validate(
                dict(
                    name=name,
                    error=error,
                    scale=scale,
                    unit=unit,
                    case_id=case,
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

    metric(
        "body_original_stiffness",
        stiffness_error(matrix(result.stiffness), reference),
        1,
        "relative",
        0,
        None,
        "independent three-point EB/axial quadrature and release elimination",
    )
    # Reconstruct C from original source geometry, without compiled equation arms or T helpers.
    lookup: dict[tuple[str, str], int] = {
        (d.node_id, d.dof): d.index for d in model.dof_map.entries
    }
    coordinates = {n.id: n.coordinates for n in request.model.nodes}
    ci: list[int] = []
    cj: list[int] = []
    cv: list[float] = []
    row = 0
    equation_units = []
    for constraint in sorted(request.model.constraints, key=lambda v: v.id):
        assert constraint.body is not None
        primary = constraint.body.reference_node_id
        xr, yr, _ = coordinates[primary]
        for node in sorted(n for n in constraint.node_ids if n != primary):
            x, y, _ = coordinates[node]
            for axis, arm in (("UX", -(y - yr)), ("UY", x - xr), ("RZ", 0.0)):
                ci.extend((row, row))
                cj.extend((lookup[node, axis], lookup[primary, axis]))
                cv.extend((1.0, -1.0))
                if axis != "RZ" and arm != 0:
                    ci.append(row)
                    cj.append(lookup[primary, "RZ"])
                    cv.append(-arm)
                equation_units.append("rad" if axis == "RZ" else "m")
                row += 1
    n, q = len(model.dof_map.entries), len(result.reduction.representatives)
    c = coo_matrix((cv, (ci, cj)), shape=(row, n)).tocsr()
    if row != len(result.reduction.equations) or q != n - row - len(
        model.dof_map.constrained_indices
    ):
        raise BackendError(
            "BODY_AFFINE_INVALID",
            "Body null-space dimension differs from source equations/supports",
        )
    ti, tj, tv = [], [], []
    for i, terms in enumerate(result.reduction.rows):
        for term in terms:
            ti.append(i)
            tj.append(term.column)
            tv.append(term.coefficient)
    t = coo_matrix((tv, (ti, tj)), shape=(n, q)).tocsr()
    if any(result.reduction.rows[i] for i in model.dof_map.constrained_indices):
        raise BackendError("BODY_AFFINE_INVALID", "Physical support retains a free affine term")
    product = (c @ t).tocoo()
    denominator = abs(c) @ abs(t)
    error = max(
        (
            abs(v) / max(abs(denominator[i, j]), 1e-300)
            for i, j, v in zip(product.row, product.col, product.data, strict=True)
        ),
        default=0.0,
    )
    metric(
        "body_affine_null_space",
        float(error),
        1,
        "relative",
        0,
        None,
        "source C*T=0 and complete independent basis",
    )
    offset = np.asarray(result.reduction.offsets)
    for unit, floor in (("m", policy.translation_absolute), ("rad", policy.rotation_absolute)):
        selected = [i for i, v in enumerate(equation_units) if v == unit]
        cc = c[selected]
        metric(
            "body_offset_compatibility_" + unit,
            float(np.max(np.abs(cc @ offset), initial=0)),
            float(np.max(abs(cc) @ abs(offset), initial=0)),
            unit,
            floor,
            None,
            "source C*u0=0 with translation/rotation units separated",
        )
    if result.reduced_stiffness is not None:
        metric(
            "body_transformed_stiffness",
            stiffness_error(matrix(result.reduced_stiffness), t.T @ reference @ t),
            1,
            "relative",
            0,
            None,
            "independently integrated original K and declared complete affine basis",
        )
    check_member_inputs(
        model, result.members, originals, request.member_stations, policy, metric, "body"
    )
    vectors = []
    constraint_actions = {}
    translation = [d.index for d in model.dof_map.entries if d.dof.startswith("U")]
    rotation = [d.index for d in model.dof_map.entries if d.dof.startswith("R")]
    origin = np.mean(np.array([node.coordinates[:2] for node in model.nodes]), axis=0)
    positions = {node.source_id: np.asarray(node.coordinates[:2]) - origin for node in model.nodes}
    for j, case_result in enumerate(result.cases):
        u = np.asarray(case_result.displacements)
        force = np.asarray(case_result.applied_loads)
        reported = np.asarray(case_result.constraint_forces)
        derived = np.asarray(c.T @ np.asarray(case_result.equation_multipliers))
        for indices, unit, floor, label in (
            (translation, "N", policy.force_absolute, "force"),
            (rotation, "N*m", policy.moment_absolute, "moment"),
        ):
            metric(
                "body_applied_" + label,
                float(np.max(np.abs(force[indices] - physical[indices, j]), initial=0)),
                float(np.max(np.abs(physical[indices, j]), initial=0)),
                unit,
                floor,
                case_result.case_id,
                "independent source loads/release condensation",
            )
            metric(
                "body_constraint_action_" + label,
                float(np.max(np.abs(reported[indices] - derived[indices]), initial=0)),
                float(np.max(np.abs(derived[indices]), initial=0)),
                unit,
                floor,
                case_result.case_id,
                "reported actions equal source C.T*lambda",
            )
        expected = t @ np.asarray(case_result.reduced_displacements) + offset
        for indices, unit, floor in (
            (translation, "m", policy.translation_absolute),
            (rotation, "rad", policy.rotation_absolute),
        ):
            metric(
                "body_affine_recovery_" + unit,
                float(np.max(np.abs(u[indices] - expected[indices]), initial=0)),
                float(np.max(np.abs(u[indices]), initial=0)),
                unit,
                floor,
                case_result.case_id,
                "original u=T*q+u0",
            )
        for unit, floor in (("m", policy.translation_absolute), ("rad", policy.rotation_absolute)):
            selected = [i for i, v in enumerate(equation_units) if v == unit]
            cc = c[selected]
            metric(
                "body_compatibility_" + unit,
                float(np.max(np.abs(cc @ u), initial=0)),
                float(np.max(abs(cc) @ abs(u), initial=0)),
                unit,
                floor,
                case_result.case_id,
                "source rigid translations and equal rotations",
            )
        metric(
            "body_constraint_work",
            abs(float(u @ derived)),
            abs(float(u @ physical[:, j])),
            "J",
            policy.energy_absolute,
            case_result.case_id,
            "compatible body actions perform zero work",
        )
        resultant = np.zeros(2)
        moment = 0.0
        moment_scale = 0.0
        for d in model.dof_map.entries:
            x, y = positions[d.node_id]
            value = float(derived[d.index])
            torque_term = 0.0
            if d.dof == "UX":
                resultant[0] += value
                torque_term = -y * value
            elif d.dof == "UY":
                resultant[1] += value
                torque_term = x * value
            elif d.dof == "RZ":
                torque_term = value
            moment += torque_term
            moment_scale += abs(torque_term)
        metric(
            "body_internal_force_resultant",
            float(np.max(np.abs(resultant))),
            float(np.sum(np.abs(derived[translation]))),
            "N",
            policy.force_absolute,
            case_result.case_id,
            "geometric rigid-group actions are self-equilibrated",
        )
        metric(
            "body_internal_moment_resultant",
            abs(moment),
            moment_scale,
            "N*m",
            policy.moment_absolute,
            case_result.case_id,
            "reference moments balance slave force arms",
        )
        vectors.append(
            CaseVectors(
                case_result.case_id, u, physical[:, j], np.asarray(case_result.support_reactions)
            )
        )
        constraint_actions[case_result.case_id] = derived
    views = member_views_from_members(result.members, model, factors_override=factors)
    physical_report = check_quality(
        model,
        sparse_data(reference),
        tuple(vectors),
        views,
        factors,
        policy,
        True,
        constraint_actions=constraint_actions,
    )
    all_metrics = (*physical_report.metrics, *metrics)
    quality = QualityReport(
        policy=policy,
        metrics=all_metrics,
        equilibrium_origin=physical_report.equilibrium_origin,
        status="failed"
        if any(m.status == "failed" for m in all_metrics)
        else "warning"
        if any(m.status == "warning" for m in all_metrics)
        else "passed",
    )
    return BodyCheckResult(
        checker_implementation_hash=checker_hash(),
        request_hash=request_hash(request),
        result_hash=digest(result.model_dump_json().encode()),
        quality=quality,
    )
