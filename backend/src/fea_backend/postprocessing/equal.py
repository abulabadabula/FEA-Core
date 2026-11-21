"""Independent Equal checks using EB shape integration, physical loads and C.T actions."""

from typing import Any

import numpy as np
from scipy.sparse import coo_matrix, csr_matrix

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.equal_results import EqualCheckResult, EqualSolveRequest, EqualSolveResult
from fea_backend.domain.models import Frame2DSection, Truss2DSection
from fea_backend.domain.results import QualityMetric, QualityPolicy, QualityReport
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.affine_members import check_member_inputs
from fea_backend.postprocessing.inputs import member_views_from_members
from fea_backend.postprocessing.quality import CaseVectors, check_quality
from fea_backend.solvers.native.equal import (
    compiled_request,
    implementation_hash,
    request_hash,
    sparse_data,
)


def independent_member_system(
    model: AnalysisModel, cases: tuple[str, ...]
) -> tuple[Any, Any, dict[str, dict[str, float]], dict[str, tuple[Any, ...]]]:
    """Element quadrature, separate from native closed-form stiffness/load/condensation."""
    n = len(model.dof_map.entries)
    materials = {m.id: m for m in model.materials}
    factors: dict[str, dict[str, float]] = {}
    for compiled_case in model.cases:
        row: dict[str, float] = {}
        for term in compiled_case.patterns:
            row[term.pattern_id] = row.get(term.pattern_id, 0.0) + term.factor
        factors[compiled_case.id] = row
    forces = np.zeros((n, len(cases)))
    rows = []
    cols = []
    data = []
    originals = {}
    for load in model.loads:
        if load.kind == "nodal":
            for i, v in load.nodal_values:
                for j, case in enumerate(cases):
                    forces[i, j] += v * factors[case].get(load.pattern_id, 0.0)
    for e in model.elements:
        section = e.section
        if not isinstance(section, (Frame2DSection, Truss2DSection)):
            raise BackendError("UNSUPPORTED_FEATURE", "Equal quadrature supports frame/truss only")
        beam = isinstance(section, Frame2DSection)
        width = 6 if beam else 4
        length = e.measure
        ea = materials[section.material_id].E * section.A
        k = np.zeros((width, width))
        f = np.zeros((width, len(cases)))
        q = np.zeros((2, len(cases)))
        for load in model.loads:
            if load.kind == "uniform_frame" and load.target_analysis_id == e.analysis_id:
                for j, case in enumerate(cases):
                    q[:, j] += np.asarray(load.values[:2]) * factors[case].get(load.pattern_id, 0.0)
        if not beam and np.any(q[1] != 0):
            raise BackendError("UNSUPPORTED_FEATURE", "Transverse truss loading is unsupported")
        for gauss, weight in zip(
            (-np.sqrt(3 / 5), 0.0, np.sqrt(3 / 5)), (5 / 9, 8 / 9, 5 / 9), strict=True
        ):
            x = (gauss + 1) / 2
            w = weight * length / 2
            axial = np.zeros(width)
            axial[[0, 3] if beam else [0, 2]] = [-1 / length, 1 / length]
            shape = np.zeros((width, 2))
            shape[0, 0] = 1 - x
            shape[3 if beam else 2, 0] = x
            k += w * ea * np.outer(axial, axial)
            if beam:
                assert isinstance(section, Frame2DSection)
                bending = np.array(
                    (
                        0,
                        (-6 + 12 * x) / length**2,
                        (-4 + 6 * x) / length,
                        0,
                        (6 - 12 * x) / length**2,
                        (-2 + 6 * x) / length,
                    )
                )
                k += w * materials[section.material_id].E * section.Iz * np.outer(bending, bending)
                shape[[1, 2, 4, 5], 1] = [
                    1 - 3 * x * x + 2 * x**3,
                    length * (x - 2 * x * x + x**3),
                    3 * x * x - 2 * x**3,
                    length * (-x * x + x**3),
                ]
            f += w * (shape @ q)
        original_k, original_f = k.copy(), f.copy()
        released = ([2] if e.releases_i else []) + ([5] if e.releases_j else [])
        if released:
            keep = [i for i in range(width) if i not in released]
            kbb = k[np.ix_(released, released)]
            condensed = np.zeros_like(k)
            cf = np.zeros_like(f)
            condensed[np.ix_(keep, keep)] = k[np.ix_(keep, keep)] - k[
                np.ix_(keep, released)
            ] @ np.linalg.solve(kbb, k[np.ix_(released, keep)])
            cf[keep] = f[keep] - k[np.ix_(keep, released)] @ np.linalg.solve(kbb, f[released])
            k, f = condensed, cf
        originals[e.source_id] = (original_k, original_f, f.copy(), q.copy())
        c, s, _ = e.local_axes[0]
        block = (
            np.array(((c, s, 0), (-s, c, 0), (0, 0, 1))) if beam else np.array(((c, s), (-s, c)))
        )
        t = np.zeros((width, width))
        half = width // 2
        t[:half, :half] = block
        t[half:, half:] = block
        kg = t.T @ k @ t
        fg = t.T @ f
        forces[list(e.dof_indices)] += fg
        for i, a in enumerate(e.dof_indices):
            for j, b in enumerate(e.dof_indices):
                if kg[i, j] != 0:
                    rows.append(a)
                    cols.append(b)
                    data.append(float(kg[i, j]))
    matrix = coo_matrix((data, (rows, cols)), shape=(n, n)).tocsr()
    matrix.sum_duplicates()
    matrix.eliminate_zeros()
    return matrix, forces, factors, originals


def check_equal(
    request: EqualSolveRequest, result: EqualSolveResult, policy: QualityPolicy | None = None
) -> EqualCheckResult:
    request = EqualSolveRequest.model_validate_json(request.model_dump_json())
    policy = policy or QualityPolicy()
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _check_equal(request, result, policy)
    except (FloatingPointError, OverflowError, np.linalg.LinAlgError):
        raise BackendError(
            "NONFINITE_RESULT", "Invalid independent Equal quality arithmetic"
        ) from None


def _check_equal(
    request: EqualSolveRequest, result: EqualSolveResult, policy: QualityPolicy
) -> EqualCheckResult:
    model, cases = compiled_request(request)
    if (
        result.request_hash != request_hash(request)
        or result.implementation_hash != implementation_hash()
        or result.compiled_hash != model.compiled_hash
        or result.revision_hash != model.revision_hash
        or result.reduction != model.equal_reduction
        or result.dof_map != model.dof_map
        or result.nodes != model.nodes
        or tuple(c.case_id for c in result.cases) != cases
    ):
        raise BackendError(
            "EQUAL_RESULT_MISMATCH", "Equal raw result differs from the frozen input/code/mapping"
        )
    reference, physical, factors, originals = independent_member_system(model, cases)
    raw = csr_matrix(
        (result.stiffness.data, result.stiffness.indices, result.stiffness.indptr),
        shape=(result.stiffness.size, result.stiffness.size),
    )
    metrics = []

    def metric(
        name: str, error: float, scale: float, unit: str, floor: float, case: str | None, basis: str
    ) -> None:
        warning = floor + policy.warning_relative * scale
        failure = floor + policy.failure_relative * scale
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

    diff = (raw - reference).tocoo()
    diag = np.sqrt(np.abs(reference.diagonal()))
    kerror = max(
        (
            abs(v) / max(diag[i] * diag[j], abs(reference[i, j]), 1e-300)
            for i, j, v in zip(diff.row, diff.col, diff.data, strict=True)
        ),
        default=0.0,
    )
    metric(
        "equal_original_stiffness",
        float(kerror),
        1,
        "relative",
        0,
        None,
        "independent three-point EB/axial quadrature and released-DOF elimination",
    )
    rows = [i for i, c in enumerate(result.reduction.column_map) if c is not None]
    columns = [result.reduction.column_map[i] for i in rows]
    t = csr_matrix(
        (np.ones(len(rows)), (rows, columns)),
        shape=(reference.shape[0], len(result.reduction.representatives)),
    )
    if result.reduced_stiffness is not None:
        expected = (t.T @ reference @ t).tocsr()
        value = result.reduced_stiffness
        actual = csr_matrix((value.data, value.indices, value.indptr), shape=expected.shape)
        diff = (actual - expected).tocoo()
        diagonal = np.sqrt(np.abs(expected.diagonal()))
        error = max(
            (
                abs(v) / max(diagonal[a] * diagonal[b], abs(expected[a, b]), 1e-300)
                for a, b, v in zip(diff.row, diff.col, diff.data, strict=True)
            ),
            default=0.0,
        )
        metric(
            "equal_transformed_stiffness",
            float(error),
            1,
            "relative",
            0,
            None,
            "independent T.T*K*T with original DOF mapping",
        )
    check_member_inputs(
        model, result.members, originals, request.member_stations, policy, metric, "equal"
    )
    groups = (
        (
            [d.index for d in model.dof_map.entries if d.dof.startswith("U")],
            "N",
            policy.force_absolute,
        ),
        (
            [d.index for d in model.dof_map.entries if d.dof.startswith("R")],
            "N*m",
            policy.moment_absolute,
        ),
    )
    constraint_actions = {}
    vectors = []
    reduction = result.reduction
    for j, case in enumerate(result.cases):
        u = np.asarray(case.displacements)
        f = np.asarray(case.applied_loads)
        c = np.asarray(case.constraint_forces)
        multipliers = np.asarray(case.equation_multipliers)
        derived = np.zeros_like(c)
        errors: dict[str, list[float]] = {"UX": [], "UY": [], "RZ": []}
        for equation, value in zip(reduction.equations, multipliers, strict=True):
            derived[equation.secondary_index] += value
            derived[equation.primary_index] -= value
            errors[equation.dof].append(
                abs(u[equation.secondary_index] - u[equation.primary_index])
            )
        for indices, unit, floor in groups:
            label = "force" if unit == "N" else "moment"
            metric(
                "equal_physical_rhs_" + label,
                float(np.max(np.abs(f[indices] - physical[indices, j]), initial=0)),
                float(np.max(np.abs(physical[indices, j]), initial=0)),
                unit,
                floor,
                case.case_id,
                "independent physical consistent loads and release elimination",
            )
            metric(
                "equal_constraint_action_" + label,
                float(np.max(np.abs(c[indices] - derived[indices]), initial=0)),
                float(np.max(np.abs(derived[indices]), initial=0)),
                unit,
                floor,
                case.case_id,
                "reported constraint force equals C.T*lambda",
            )
        q = np.asarray(case.reduced_displacements)
        expected = np.asarray(
            [
                reduction.offsets[i] if column is None else q[column]
                for i, column in enumerate(reduction.column_map)
            ]
        )
        for rotational, unit, floor in (
            (False, "m", policy.translation_absolute),
            (True, "rad", policy.rotation_absolute),
        ):
            indices = [
                d.index for d in model.dof_map.entries if d.dof.startswith("R") == rotational
            ]
            compatibility = max(
                (
                    v
                    for dof, values in errors.items()
                    if dof.startswith("R") == rotational
                    for v in values
                ),
                default=0.0,
            )
            scale = float(np.max(np.abs(u[indices]), initial=0))
            metric(
                "equal_compatibility_" + unit,
                compatibility,
                scale,
                unit,
                floor,
                case.case_id,
                "all declared C*u=0 rows",
            )
            metric(
                "equal_affine_recovery_" + unit,
                float(np.max(np.abs(u[indices] - expected[indices]), initial=0)),
                scale,
                unit,
                floor,
                case.case_id,
                "full original u equals T*q+u0",
            )
        metric(
            "equal_constraint_work",
            abs(float(u @ c)),
            abs(float(u @ f)),
            "J",
            policy.energy_absolute,
            case.case_id,
            "homogeneous Equal constraints perform zero compatible work",
        )
        constraint_actions[case.case_id] = c
        vectors.append(CaseVectors(case.case_id, u, f, np.asarray(case.support_reactions)))
    views = member_views_from_members(result.members, model, factors_override=factors)
    original = check_quality(
        model,
        sparse_data(reference),
        tuple(vectors),
        views,
        factors,
        policy,
        True,
        constraint_actions=constraint_actions,
    )
    all_metrics = (*original.metrics, *metrics)
    quality = QualityReport(
        policy=policy,
        metrics=all_metrics,
        equilibrium_origin=original.equilibrium_origin,
        status="failed"
        if any(m.status == "failed" for m in all_metrics)
        else "warning"
        if any(m.status == "warning" for m in all_metrics)
        else "passed",
    )
    return EqualCheckResult(
        request_hash=request_hash(request),
        result_hash=digest(result.model_dump_json().encode()),
        quality=quality,
    )
