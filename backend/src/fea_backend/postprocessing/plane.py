"""Independent offline CST/Q4 checks. Never imports or calls a solver.

Rebuilds element operators/consistent loads from compiled geometry using a separate
formulation; no factorization and no global dense matrix. Raw solver diagnostics
are observations, not the acceptance criterion. Production publication is separate.
"""

import json
from dataclasses import dataclass
from math import sqrt
from pathlib import Path

import numpy as np
import scipy
from pydantic import ValidationError
from scipy.sparse import coo_matrix, csr_matrix

from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import Material, SurfaceSection
from fea_backend.domain.plane import (
    PlaneCheckResult,
    PlaneCheckSettings,
    PlaneSolveRequest,
    PlaneSolveResult,
    plane_request_hash,
)
from fea_backend.domain.results import QualityMetric, QualityReport
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model

Array = np.ndarray[tuple[int, ...], np.dtype[np.float64]]


def checker_hash() -> str:
    root = Path(__file__).resolve().parents[1]
    names = (
        "postprocessing/plane.py",
        "postprocessing/plane_members.py",
        "postprocessing/recovery.py",
        "domain/plane.py",
        "domain/results.py",
        "domain/numerics.py",
        "domain/models.py",
        "domain/contracts.py",
        "domain/compilation.py",
        "domain/serialization.py",
        "domain/validation.py",
        "errors.py",
        "preprocessing/compiler.py",
        "preprocessing/geometry.py",
        "preprocessing/validation.py",
    )
    return digest(
        json.dumps(
            {name: digest((root / name).read_bytes()) for name in names},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    )


@dataclass(frozen=True)
class Point:
    natural: tuple[float, float]
    N: Array
    B: Array
    volume: float
    xy: Array


@dataclass(frozen=True)
class Cell:
    indices: tuple[int, ...]
    xy: Array
    D: Array
    nu: float
    E: float
    thickness: float
    mode: str
    points: tuple[Point, ...]
    area: float
    centroid: Array


def _cell(model: AnalysisModel, index: int, materials: dict[str, Material]) -> Cell:
    element = model.elements[index]
    section = element.section
    if not isinstance(section, SurfaceSection) or element.kind not in {"plane3", "plane4"}:
        raise BackendError("UNSUPPORTED_FEATURE", "Independent plane checking requires pure CST/Q4")
    material = materials[section.material_id]
    if material.nu is None or section.behavior not in {"plane-stress", "plane-strain"}:
        raise BackendError("UNSUPPORTED_FEATURE", "Plane material/behavior is unspecified")
    E, nu = material.E, material.nu
    mode = section.behavior
    if mode == "plane-strain" and nu >= 0.49:
        raise BackendError("UNSUPPORTED_FEATURE", "Near-incompressible plane strain is unverified")
    if mode == "plane-stress":
        D = E / (1 - nu * nu) * np.array(((1.0, nu, 0.0), (nu, 1.0, 0.0), (0.0, 0.0, (1 - nu) / 2)))
    else:
        D = (
            E
            / ((1 + nu) * (1 - 2 * nu))
            * np.array(((1 - nu, nu, 0.0), (nu, 1 - nu, 0.0), (0.0, 0.0, (1 - 2 * nu) / 2)))
        )
    xy = np.asarray(
        [model.nodes[i].coordinates[:2] for i in element.node_indices], dtype=np.float64
    )
    shifted = xy - xy[0]
    count = len(xy)
    cross = np.array(
        [
            shifted[i, 0] * shifted[(i + 1) % count, 1]
            - shifted[(i + 1) % count, 0] * shifted[i, 1]
            for i in range(count)
        ]
    )
    area = float(np.sum(cross) / 2)
    if area <= 0:
        raise BackendError("INVALID_ELEMENT_JACOBIAN", "Nonpositive oriented plane area")
    centroid = (
        sum((shifted[i] + shifted[(i + 1) % count]) * cross[i] for i in range(count)) / (6 * area)
        + xy[0]
    )
    points = []
    quadrature: tuple[tuple[float, float, float], ...]
    if count == 3:
        gradients = np.array(
            (
                (shifted[1, 1] - shifted[2, 1], shifted[2, 0] - shifted[1, 0]),
                (shifted[2, 1], -shifted[2, 0]),
                (-shifted[1, 1], shifted[1, 0]),
            )
        ) / (2 * area)
        jacobian = np.column_stack((shifted[1], shifted[2]))
        if np.linalg.cond(jacobian) > 1e6:
            raise BackendError("ELEMENT_DISTORTION", "Triangle Jacobian condition exceeds limit")
        quadrature = ((1 / 3, 1 / 3, 0.5),)
    else:
        gradients = np.zeros((count, 2))
        g = 1 / sqrt(3)
        quadrature = ((-g, -g, 1.0), (g, -g, 1.0), (g, g, 1.0), (-g, g, 1.0))
    for xi, eta, weight in (
        *(
            (a, b, 0.0)
            for a, b in ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))
            if count == 4
        ),
        *quadrature,
    ):
        if count == 3:
            N = np.full(3, 1 / 3)
            determinant = 2 * area
        else:
            N = (
                np.array(
                    (
                        (1 - xi) * (1 - eta),
                        (1 + xi) * (1 - eta),
                        (1 + xi) * (1 + eta),
                        (1 - xi) * (1 + eta),
                    )
                )
                / 4
            )
            natural = (
                np.array(
                    (
                        (-(1 - eta), -(1 - xi)),
                        (1 - eta, -(1 + xi)),
                        (1 + eta, 1 + xi),
                        (-(1 + eta), 1 - xi),
                    )
                )
                / 4
            )
            jacobian = natural.T @ shifted
            determinant = float(np.linalg.det(jacobian))
            if determinant <= 0 or np.linalg.cond(jacobian) > 1e6:
                raise BackendError("INVALID_ELEMENT_JACOBIAN", "Invalid/distorted Q4 Jacobian")
            gradients = np.linalg.solve(jacobian, natural.T).T
        if weight == 0:
            continue
        B = np.zeros((3, 2 * count))
        for i, (dx, dy) in enumerate(gradients):
            B[:, 2 * i : 2 * i + 2] = ((dx, 0.0), (0.0, dy), (dy, dx))
        points.append(
            Point((xi, eta), N, B, determinant * weight * section.thickness, xy[0] + N @ shifted)
        )
    return Cell(
        element.dof_indices, xy, D, nu, E, section.thickness, mode, tuple(points), area, centroid
    )


def _factors(model: AnalysisModel, ids: tuple[str, ...]) -> dict[str, dict[str, float]]:
    definitions = {c.id: c for c in model.cases}
    closure = set(ids)
    pending = list(ids)
    while pending:
        case = definitions.get(pending.pop())
        if case is None or case.kind not in {"linear_static", "linear_add"}:
            raise BackendError("UNSUPPORTED_FEATURE", "Plane checking requires signed static cases")
        for dep in case.cases:
            if dep.case_id not in closure:
                closure.add(dep.case_id)
                pending.append(dep.case_id)
    result: dict[str, dict[str, float]] = {}
    weights: dict[str, float] = {}
    work = 0
    for case in model.cases:
        if case.id not in closure:
            continue
        row: dict[str, float] = {}
        weights[case.id] = 1.0 if case.kind == "linear_static" else 0.0
        terms = (
            ((v.pattern_id, v.factor) for v in case.patterns)
            if case.kind == "linear_static"
            else (
                (p, term.factor * f) for term in case.cases for p, f in result[term.case_id].items()
            )
        )
        for pattern, factor in terms:
            work += 1
            if work > 500_000:
                raise BackendError("INPUT_INVALID", "Plane coefficient expansion budget exceeded")
            row[pattern] = row.get(pattern, 0.0) + factor
        for term in case.cases:
            weights[case.id] += term.factor * weights[term.case_id]
        if not all(np.isfinite(v) for v in row.values()):
            raise BackendError("NONFINITE_RESULT", "Plane case coefficients overflow")
        result[case.id] = row
    if any(d.prescribed_value not in (None, 0.0) for d in model.dof_map.entries) and any(
        not np.isclose(weights[c], 1.0, rtol=0, atol=1e-12) for c in ids
    ):
        raise BackendError(
            "UNSUPPORTED_FEATURE", "Combination would rescale prescribed displacement"
        )
    return {case: result[case] for case in ids}


def _check(
    request: PlaneSolveRequest, raw: PlaneSolveResult, settings: PlaneCheckSettings
) -> PlaneCheckResult:
    try:
        request = PlaneSolveRequest.model_validate_json(request.model_dump_json())
        raw = PlaneSolveResult.model_validate_json(raw.model_dump_json())
        settings = PlaneCheckSettings.model_validate_json(settings.model_dump_json())
    except (ValidationError, ValueError) as exc:
        raise BackendError(
            "RESULT_INPUT_INVALID", "Invalid or nonfinite plane request/result"
        ) from exc
    if raw.system is None:
        raise BackendError("PLANE_SYSTEM_REQUIRED", "Legacy result lacks portable CSR/node data")
    if (np.__version__, scipy.__version__) != (raw.system.numpy_version, raw.system.scipy_version):
        raise BackendError("PINNED_POSTPROCESSOR_UNAVAILABLE", "Plane checker dependencies differ")
    compilation = compile_model(
        request.model,
        CompileRequest(
            revision_id=request.revision_id,
            revision_hash=content_hash(request.model),
            settings=request.compiler,
        ),
    )
    if compilation.model is None:
        raise BackendError("RESULT_BINDING_INVALID", "Plane request cannot be compiled")
    model = compilation.model
    ids = request.case_ids if request.case_ids is not None else tuple(c.id for c in model.cases)
    n = len(model.dof_map.entries)
    if (
        not 0 < n <= 50_000
        or not ids
        or len(ids) > 32
        or len(set(ids)) != len(ids)
        or n * len(ids) > 1_000_000
        or sum(1 if e.kind == "plane3" else 4 for e in model.elements) * len(ids) > 100_000
    ):
        raise BackendError("INPUT_INVALID", "Plane check resource/case limit exceeded")
    if (
        raw.request_hash != plane_request_hash(request)
        or raw.revision_hash != model.revision_hash
        or raw.compiled_hash != model.compiled_hash
        or raw.dof_map != model.dof_map
        or raw.system.nodes != model.nodes
        or tuple(c.case_id for c in raw.cases) != ids
    ):
        raise BackendError(
            "RESULT_BINDING_INVALID", "Plane result differs from frozen offline request"
        )
    quality = assess_response(model, request, raw, settings, _factors(model, ids))
    return PlaneCheckResult(
        checker_implementation_hash=checker_hash(),
        declared_solver_implementation_hash=raw.implementation_hash,
        result_checksum=digest(
            json.dumps(
                raw.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
        ),
        request_hash=raw.request_hash,
        revision_hash=raw.revision_hash,
        compiled_hash=raw.compiled_hash,
        settings=settings,
        quality=quality,
    )


def assess_response(
    model: AnalysisModel,
    request: PlaneSolveRequest,
    raw: PlaneSolveResult,
    settings: PlaneCheckSettings,
    factors: dict[str, dict[str, float]],
) -> QualityReport:
    """Numerical assessment after frozen binding, also for trusted in-memory superposition.

    Does not certify a derived response as a new solver execution or change its revision.
    Callers first check the original payload, then construct bounded derived responses.
    """
    n = len(model.dof_map.entries)
    ids = tuple(c.case_id for c in raw.cases)
    assert raw.system is not None
    mixed = any(e.kind in {"frame2d", "truss2d"} for e in model.elements)
    plane_elements = tuple(e for e in model.elements if e.kind in {"plane3", "plane4"})
    if not plane_elements or any(
        e.kind not in {"plane3", "plane4", "frame2d", "truss2d"} for e in model.elements
    ):
        raise BackendError(
            "UNSUPPORTED_FEATURE",
            "Mixed check requires planar continuum and verified planar members",
        )
    if mixed and not settings.allow_mixed:
        raise BackendError(
            "UNSUPPORTED_FEATURE",
            "Mixed member/plane checking requires explicit allow_mixed settings",
        )
    if len(raw.system.stiffness.data) > 64 * len(model.elements):
        raise BackendError("RESULT_MAPPING_INVALID", "Plane CSR nonzero limit exceeded")
    materials = {m.id: m for m in model.materials}
    cells = {
        e.analysis_id: _cell(model, i, materials)
        for i, e in enumerate(model.elements)
        if e.kind in {"plane3", "plane4"}
    }
    by_source = {e.source_id: e for e in plane_elements}
    if {(p.entity_id, p.case_id) for p in raw.plane_elements} != {
        (e.source_id, c) for e in plane_elements for c in ids
    }:
        raise BackendError("RESULT_MAPPING_INVALID", "Missing, duplicate or unknown plane result")
    rows, columns, values = [], [], []
    for cell in cells.values():
        local = sum(
            (p.B.T @ cell.D @ p.B * p.volume for p in cell.points),
            np.zeros((len(cell.indices), len(cell.indices))),
        )
        for i, row in enumerate(cell.indices):
            for j, column in enumerate(cell.indices):
                if local[i, j] != 0:
                    rows.append(row)
                    columns.append(column)
                    values.append(float(local[i, j]))
    expected = coo_matrix((values, (rows, columns)), shape=(n, n)).tocsr()
    provided = raw.system.stiffness
    observed = csr_matrix((provided.data, provided.indices, provided.indptr), shape=(n, n))
    origin = np.asarray(model.nodes[0].coordinates[:2])
    positions = {node.source_id: np.asarray(node.coordinates[:2]) - origin for node in model.nodes}
    force = np.zeros((n, len(ids)))
    physical = np.zeros((3, len(ids)))

    def apply(pattern: str, indices: tuple[int, ...], vector: Array, resultant: Array) -> None:
        scales = np.asarray([factors[case].get(pattern, 0.0) for case in ids])
        force[list(indices)] += vector[:, None] * scales
        physical[:] += resultant[:, None] * scales

    def edge(pattern: str, cell: Cell, index: int, traction: Array) -> None:
        if not 0 <= index < len(cell.xy):
            raise BackendError("RESULT_MAPPING_INVALID", "Invalid plane traction edge")
        j = (index + 1) % len(cell.xy)
        total = traction * cell.thickness * np.linalg.norm(cell.xy[j] - cell.xy[index])
        vector = np.zeros((len(cell.xy), 2))
        vector[[index, j]] = total / 2
        center = (cell.xy[index] - origin + cell.xy[j] - origin) / 2
        apply(
            pattern,
            cell.indices,
            vector.ravel(),
            np.array((total[0], total[1], center[0] * total[1] - center[1] * total[0])),
        )

    for load in model.loads:
        if load.kind == "nodal":
            for index, value in load.nodal_values:
                entry = model.dof_map.entries[index]
                xy = positions[entry.node_id]
                res = (
                    np.array((value, 0.0, -xy[1] * value))
                    if entry.dof == "UX"
                    else np.array((0.0, value, xy[0] * value))
                    if entry.dof == "UY"
                    else np.array((0.0, 0.0, value))
                )
                apply(load.pattern_id, (index,), np.array([value]), res)
        elif load.kind == "body_force":
            cell = cells[load.target_analysis_id]
            body = np.asarray(load.values[:2])
            vector = sum(
                ((p.N[:, None] * body * p.volume).ravel() for p in cell.points),
                np.zeros(len(cell.indices)),
            )
            total = body * cell.thickness * cell.area
            xy = cell.centroid - origin
            apply(
                load.pattern_id,
                cell.indices,
                vector,
                np.array((total[0], total[1], xy[0] * total[1] - xy[1] * total[0])),
            )
        elif load.kind == "edge_traction" and load.edge is not None:
            edge(
                load.pattern_id,
                cells[load.target_analysis_id],
                load.edge,
                np.asarray(load.values[:2]),
            )
        elif load.kind == "uniform_frame" and mixed:
            continue  # Independently integrated by the member contribution checker.
        else:
            raise BackendError("UNSUPPORTED_FEATURE", "Unsupported plane check load")
    seen = {load.source_id for load in model.loads}
    patterns = {p.id for p in model.patterns}
    for extra in request.edge_tractions:
        if (
            extra.id in seen
            or extra.element_id not in by_source
            or extra.pattern_id not in patterns
        ):
            raise BackendError(
                "RESULT_MAPPING_INVALID", "Invalid/duplicate legacy traction reference"
            )
        seen.add(extra.id)
        edge(
            extra.pattern_id,
            cells[by_source[extra.element_id].analysis_id],
            extra.edge,
            np.asarray(extra.traction),
        )
    member_energies = {c.case_id: 0.0 for c in raw.cases}
    member_metrics: tuple[QualityMetric, ...] = ()
    if mixed:
        from fea_backend.postprocessing.plane_members import contributions

        member_k, member_f, member_physical, member_energies, member_metrics = contributions(
            model, request, raw, factors, settings.policy
        )
        expected = (expected + member_k).tocsr()
        force += member_f
        physical += member_physical
    elif raw.members:
        raise BackendError("RESULT_MAPPING_INVALID", "Pure plane result contains unknown members")
    metrics = list(member_metrics)
    policy = settings.policy

    def maximum(v: Array) -> float:
        return float(np.max(np.abs(v), initial=0.0))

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

    matrix_error = maximum((observed - expected).data) / max(maximum(expected.data), 1e-300)
    if mixed:
        difference = (observed - expected).tocoo()
        diagonal = np.abs(expected.diagonal())
        matrix_error = max(
            (
                abs(float(v)) / max(float(np.sqrt(diagonal[i]) * np.sqrt(diagonal[j])), 1e-300)
                for i, j, v in zip(difference.row, difference.col, difference.data, strict=True)
            ),
            default=0.0,
        )
    metric(
        "plane_stiffness",
        matrix_error,
        1.0,
        "relative",
        0.0,
        None,
        "independent CST/Q4 and optional EB/truss assembly; "
        "mixed K errors scaled by work-conjugate diagonal",
    )
    lookup = {(p.entity_id, p.case_id): p for p in raw.plane_elements}
    fixed = list(model.dof_map.constrained_indices)
    free = list(model.dof_map.free_indices)
    translations = [d.index for d in model.dof_map.entries if d.dof in {"UX", "UY"}]
    rotations = [d.index for d in model.dof_map.entries if d.dof == "RZ"]
    translation_set = set(translations)
    free_translations = [i for i in free if i in translation_set]

    def resultant(v: Array) -> Array:
        total = np.zeros(3)
        for d in model.dof_map.entries:
            x, y = positions[d.node_id]
            total += (
                np.array((v[d.index], 0.0, -y * v[d.index]))
                if d.dof == "UX"
                else np.array((0.0, v[d.index], x * v[d.index]))
                if d.dof == "UY"
                else np.array((0.0, 0.0, v[d.index]))
            )
        return total

    for column, case in enumerate(raw.cases):
        u, f, r = (np.asarray(v) for v in (case.displacements, case.applied_loads, case.reactions))
        actual = np.asarray(expected @ u)
        reference_force = force[:, column]
        reference_reaction = actual - reference_force
        scale = max(
            maximum(reference_force[translations]),
            maximum(actual[translations]),
            maximum(reference_reaction[translations]),
        )
        metric(
            "plane_consistent_rhs",
            maximum((f - reference_force)[translations]),
            scale,
            "N",
            policy.force_absolute,
            case.case_id,
            "independent physical load density integration",
        )
        metric(
            "plane_free_residual",
            maximum(reference_reaction[free_translations]),
            scale,
            "N",
            policy.force_absolute,
            case.case_id,
            "independent K*u-f on free DOFs",
        )
        metric(
            "plane_reactions",
            maximum((r - reference_reaction)[translations]),
            scale,
            "N",
            policy.force_absolute,
            case.case_id,
            "independent K*u-f on all DOFs",
        )
        fixed_translations = [i for i in fixed if model.dof_map.entries[i].dof in {"UX", "UY"}]
        target = np.array(
            [model.dof_map.entries[i].prescribed_value for i in fixed_translations], dtype=float
        )
        metric(
            "plane_prescribed",
            maximum(u[fixed_translations] - target),
            maximum(u[translations]),
            "m",
            policy.translation_absolute,
            case.case_id,
            "explicit frozen boundary values",
        )
        moment_scale = max(
            maximum(reference_force[rotations]),
            maximum(actual[rotations]),
            maximum(reference_reaction[rotations]),
        )
        if mixed:
            for name, error in (
                ("mixed_consistent_rhs_moment", maximum((f - reference_force)[rotations])),
                (
                    "mixed_free_residual_moment",
                    maximum(
                        reference_reaction[
                            [i for i in free if model.dof_map.entries[i].dof == "RZ"]
                        ]
                    ),
                ),
                ("mixed_reactions_moment", maximum((r - reference_reaction)[rotations])),
            ):
                metric(
                    name,
                    error,
                    moment_scale,
                    "N*m",
                    policy.moment_absolute,
                    case.case_id,
                    "independent work-conjugate rotational DOFs",
                )
            fixed_rotations = [i for i in fixed if model.dof_map.entries[i].dof == "RZ"]
            target_r = np.asarray(
                [model.dof_map.entries[i].prescribed_value for i in fixed_rotations], dtype=float
            )
            metric(
                "mixed_prescribed_rotation",
                maximum(u[fixed_rotations] - target_r),
                maximum(u[rotations]),
                "rad",
                policy.rotation_absolute,
                case.case_id,
                "frozen RZ boundary values; plane has no rotational stiffness",
            )
        supported = np.zeros(n)
        supported[fixed] = r[fixed]
        balance = physical[:, column] + resultant(supported)
        equivalent = resultant(f) - physical[:, column]
        length = max((float(np.linalg.norm(v)) for v in positions.values()), default=1.0)
        for label, vector in (("balance", balance), ("load_resultant", equivalent)):
            metric(
                "plane_" + label + "_force",
                maximum(vector[:2]),
                scale,
                "N",
                policy.force_absolute,
                case.case_id,
                "polygon body-force and edge-centroid analytic resultants",
            )
            metric(
                "plane_" + label + "_moment",
                abs(float(vector[2])),
                max(scale * length, moment_scale),
                "N*m",
                policy.moment_absolute,
                case.case_id,
                "moments about first frozen node",
            )
        energy = float(u @ actual)
        work = float(u @ reference_force + u[fixed] @ r[fixed])
        metric(
            "plane_energy",
            abs(energy - work),
            max(abs(energy), abs(work)),
            "J",
            policy.energy_absolute,
            case.case_id,
            "independent uKu=u*f+u_c*r_c",
        )
        metric(
            "plane_reported_energy",
            abs(energy / 2 - case.measurements.discrete_strain_energy),
            abs(energy) / 2,
            "J",
            policy.energy_absolute,
            case.case_id,
            "reported discrete energy versus independent K",
        )
        metric(
            "plane_nonnegative_energy",
            max(0.0, -energy / 2),
            abs(energy) / 2,
            "J",
            policy.energy_absolute,
            case.case_id,
            "not a stability or mesh-convergence certificate",
        )
        errors = {label: 0.0 for label in ("strain", "stress", "coordinates", "measure")}
        integrated = member_energies[case.case_id]
        for element in plane_elements:
            cell = cells[element.analysis_id]
            reported = lookup[element.source_id, case.case_id]
            if reported.topology != element.kind or reported.formulation != element.formulation:
                raise BackendError(
                    "RESULT_MAPPING_INVALID", "Plane result topology/formulation differs"
                )
            for point, reported_point in zip(cell.points, reported.points, strict=True):
                strain = point.B @ u[list(cell.indices)]
                stress = cell.D @ strain
                zz = cell.nu * sum(stress[:2]) if cell.mode == "plane-strain" else 0.0
                ezz = -cell.nu / cell.E * sum(stress[:2]) if cell.mode == "plane-stress" else 0.0
                integrated += float(strain @ stress * point.volume)
                for label, expected_values, raw_values, floor in (
                    (
                        "strain",
                        np.array((*strain, ezz)),
                        np.array((*reported_point.strain, reported_point.epsilon_zz)),
                        settings.strain_absolute,
                    ),
                    (
                        "stress",
                        np.array((*stress, zz)),
                        np.array((*reported_point.stress, reported_point.sigma_zz)),
                        settings.stress_absolute,
                    ),
                ):
                    errors[label] = max(
                        errors[label],
                        max(0.0, maximum(raw_values - expected_values) - floor)
                        / max(maximum(expected_values), floor),
                    )
                geometry_floor = max(
                    policy.translation_absolute, 10 * np.finfo(float).eps * maximum(cell.xy)
                )
                extent = max(maximum(cell.xy - cell.xy[0]), 1e-30)
                errors["coordinates"] = max(
                    errors["coordinates"],
                    max(
                        0.0,
                        maximum(np.asarray(reported_point.coordinates[:2]) - point.xy)
                        - geometry_floor,
                    )
                    / extent,
                    abs(reported_point.coordinates[2]) / extent,
                    maximum(np.asarray(reported_point.natural_coordinates) - point.natural),
                )
                errors["measure"] = max(
                    errors["measure"],
                    abs(reported_point.integration_measure - point.volume) / point.volume,
                )
        metric(
            "plane_integrated_energy",
            abs(energy - integrated),
            max(abs(energy), abs(integrated)),
            "J",
            policy.energy_absolute,
            case.case_id,
            "independently integrated plane epsilon^T D epsilon plus condensed member nodal energy",
        )
        for label, error in errors.items():
            metric(
                "plane_point_" + label,
                error,
                1.0,
                "relative",
                0.0,
                case.case_id,
                "worst point-local relative excess after declared absolute floor; no smoothing",
            )
    return QualityReport(
        policy=policy,
        status="failed"
        if any(m.status == "failed" for m in metrics)
        else "warning"
        if any(m.status == "warning" for m in metrics)
        else "passed",
        metrics=tuple(metrics),
        equilibrium_origin=(float(origin[0]), float(origin[1]), 0.0),
    )


def check_plane(
    request: PlaneSolveRequest,
    raw: PlaneSolveResult,
    settings: PlaneCheckSettings | None = None,
) -> PlaneCheckResult:
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _check(request, raw, settings or PlaneCheckSettings())
    except (FloatingPointError, OverflowError) as exc:
        raise BackendError(
            "NONFINITE_RESULT", "Nonfinite independent plane check arithmetic"
        ) from exc
