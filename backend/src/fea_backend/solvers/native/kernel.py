"""COO assembly, scaled sparse LU, multiple RHS, explicit reactions and raw diagnostics."""

import hashlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import LinearOperator, norm, onenormest, splu

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import Frame2DSection, SurfaceSection, Truss2DSection
from fea_backend.domain.plane import EdgeTraction
from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import (
    Array,
    Condensation,
    ElementResponse,
    condense,
    frame_stiffness,
    transformation,
    truss_stiffness,
    uniform_load,
)
from fea_backend.solvers.native.elements import (
    sample_element as sample_element,
)
from fea_backend.solvers.native.plane_elements import PlaneElement, build_plane


@dataclass(frozen=True)
class CaseDiagnostics:
    free_residual: float
    equilibrium: tuple[float, float, float]
    equilibrium_relative: float
    strain_energy: float
    load_work: float
    prescribed_work: float
    energy_relative: float


@dataclass(frozen=True)
class NativeSolution:
    stiffness: Any  # scipy CSR boundary; never converted to a global dense matrix
    loads: Array
    displacements: Array
    reactions: Array
    cases: tuple[str, ...]
    elements: dict[str, ElementResponse]
    diagnostics: tuple[CaseDiagnostics, ...]
    condition_estimate: float
    factorization_key: str
    factorizations: int
    plane_elements: dict[str, PlaneElement] = field(default_factory=dict)


@dataclass(frozen=True)
class ElementAssembly:
    source_id: str
    indices: tuple[int, ...]
    transform: Array
    condensation: Condensation
    length: float
    EA: float
    EI: float | None
    kind: str


def _finite(*values: Array) -> None:
    if any(not np.isfinite(value).all() for value in values):
        raise BackendError("NONFINITE_RESULT", "Non-finite numerical data or output")


def _case_factors(
    model: AnalysisModel, requested: tuple[str, ...] | None
) -> tuple[tuple[str, ...], Array]:
    if len(model.patterns) > 50_000 or len(model.cases) > 10_000:
        raise BackendError("INPUT_INVALID", "Native pattern/case definition limit exceeded")
    pattern_ids = [p.id for p in model.patterns]
    lookup = {key: i for i, key in enumerate(pattern_ids)}
    definitions = {c.id: c for c in model.cases}
    cases = requested if requested is not None else tuple(definitions)
    if len(cases) > 32:
        raise BackendError("INPUT_INVALID", "Native batch supports at most 32 cases")
    if not cases or len(set(cases)) != len(cases):
        raise BackendError("UNSUPPORTED_FEATURE", "Missing or duplicate requested cases")
    closure, pending = set(cases), list(cases)
    while pending:
        key = pending.pop()
        definition = definitions.get(key)
        if definition is None or definition.kind not in {"linear_static", "linear_add"}:
            raise BackendError("UNSUPPORTED_FEATURE", "Requested dependency is not linear static")
        for dependency in definition.cases:
            if dependency.case_id not in closure:
                closure.add(dependency.case_id)
                pending.append(dependency.case_id)
    factors: dict[str, dict[int, float]] = {}
    boundary_weights: dict[str, float] = {}
    expansion_work = 0
    for case in model.cases:
        if case.id not in closure:
            continue
        vector: dict[int, float] = {}
        if case.kind == "linear_static":
            boundary_weights[case.id] = 1.0
            for value in case.patterns:
                expansion_work += 1
                if value.pattern_id not in lookup:
                    raise BackendError("INPUT_INVALID", "Invalid load pattern reference")
                index = lookup[value.pattern_id]
                vector[index] = vector.get(index, 0.0) + value.factor
        elif case.kind == "linear_add":
            boundary_weights[case.id] = 0.0
            for coefficient in case.cases:
                if coefficient.case_id not in factors:
                    raise BackendError(
                        "UNSUPPORTED_FEATURE", "Combination is not a linear static DAG"
                    )
                for index, factor_value in factors[coefficient.case_id].items():
                    expansion_work += 1
                    if expansion_work > 500_000:
                        raise BackendError(
                            "INPUT_INVALID", "Case coefficient expansion budget exceeded"
                        )
                    vector[index] = vector.get(index, 0.0) + coefficient.factor * factor_value
                boundary_weights[case.id] += (
                    coefficient.factor * boundary_weights[coefficient.case_id]
                )
        else:
            raise BackendError("UNSUPPORTED_FEATURE", "Only linear static cases can be solved")
        factors[case.id] = vector
        if expansion_work > 500_000:
            raise BackendError("INPUT_INVALID", "Case coefficient expansion budget exceeded")
    if any(c not in factors for c in cases):
        raise BackendError("UNSUPPORTED_FEATURE", "Requested case is missing or not linear static")
    if any(e.prescribed_value not in (None, 0.0) for e in model.dof_map.entries) and any(
        not np.isclose(boundary_weights[c], 1.0, rtol=0, atol=1e-12) for c in cases
    ):
        raise BackendError(
            "UNSUPPORTED_FEATURE", "Linear combination would scale nonzero settlements"
        )
    matrix = np.zeros((len(pattern_ids), len(cases)), dtype=np.float64)
    for column, case_id in enumerate(cases):
        for index, resolved_factor in factors[case_id].items():
            matrix[index, column] = resolved_factor
    _finite(matrix)
    return cases, matrix


@dataclass(frozen=True)
class AssembledSystem:
    stiffness: Any
    loads: Array
    cases: tuple[str, ...]
    fixed: tuple[int, ...]
    free: tuple[int, ...]
    elements: dict[str, ElementAssembly]
    distributed: dict[str, Array]
    full_loads: dict[str, Array]
    planes: dict[str, PlaneElement]


def assemble_system(
    model: AnalysisModel,
    case_ids: tuple[str, ...] | None = None,
    edge_tractions: tuple[EdgeTraction, ...] = (),
) -> AssembledSystem:
    """Assemble the original physical system without applying supports or MPC."""
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _assemble_system(model, case_ids, edge_tractions)
    except (FloatingPointError, OverflowError):
        raise BackendError("NONFINITE_RESULT", "Nonfinite original-system assembly") from None


def _assemble_system(
    model: AnalysisModel, case_ids: tuple[str, ...] | None, edge_tractions: tuple[EdgeTraction, ...]
) -> AssembledSystem:
    n = len(model.dof_map.entries)
    if not model.nodes or not model.elements or not 0 < n <= 50_000:
        raise BackendError("INPUT_INVALID", "Empty or oversized native system")
    if tuple(e.index for e in model.dof_map.entries) != tuple(range(n)):
        raise BackendError("INPUT_INVALID", "Non-contiguous DOF map")
    if tuple(node.solver_index for node in model.nodes) != tuple(range(len(model.nodes))):
        raise BackendError("INPUT_INVALID", "Non-contiguous node map")
    node_ids = {node.source_id for node in model.nodes}
    dof_indices: dict[tuple[str, str], int] = {
        (d.node_id, d.dof): d.index for d in model.dof_map.entries
    }
    if (
        len(node_ids) != len(model.nodes)
        or len(dof_indices) != n
        or any(d.node_id not in node_ids for d in model.dof_map.entries)
    ):
        raise BackendError("INPUT_INVALID", "Inconsistent node/DOF mapping")
    if any(node.coordinates[2] != 0 for node in model.nodes):
        raise BackendError("UNSUPPORTED_FEATURE", "Native coordinates must lie in XY")
    fixed = tuple(e.index for e in model.dof_map.entries if e.prescribed_value is not None)
    free = tuple(e.index for e in model.dof_map.entries if e.prescribed_value is None)
    if (free, fixed) != (model.dof_map.free_indices, model.dof_map.constrained_indices):
        raise BackendError("INPUT_INVALID", "Inconsistent boundary partition")
    if any(d.dof not in {"UX", "UY", "RZ"} for d in model.dof_map.entries):
        raise BackendError("UNSUPPORTED_FEATURE", "Native engine only supports planar DOFs")
    cases, factors = _case_factors(model, case_ids)
    if len(cases) > 32:
        raise BackendError("INPUT_INVALID", "Native batch supports at most 32 cases")
    m = len(cases)
    loads = np.zeros((n, m), dtype=np.float64)
    material = {v.id: v for v in model.materials}
    elements: dict[str, ElementAssembly] = {}
    by_analysis: dict[str, ElementAssembly] = {}
    planes: dict[str, PlaneElement] = {}
    plane_indices: dict[str, tuple[int, ...]] = {}
    plane_analysis: dict[str, str] = {}
    rows: list[int] = []
    columns: list[int] = []
    data: list[float] = []
    for element in model.elements:
        if element.kind in {"plane3", "plane4"}:
            section = element.section
            if (
                not isinstance(section, SurfaceSection)
                or section.material_id not in material
                or element.formulation not in {"plane-stress", "plane-strain"}
                or section.behavior != element.formulation
                or len(element.node_indices) != (3 if element.kind == "plane3" else 4)
                or len(set(element.node_indices)) != len(element.node_indices)
                or any(not 0 <= i < len(model.nodes) for i in element.node_indices)
                or element.releases_i
                or element.releases_j
            ):
                raise BackendError(
                    "INPUT_INVALID", "Invalid plane section/connectivity/formulation"
                )
            expected = tuple(
                dof_indices.get((model.nodes[i].source_id, dof), -1)
                for i in element.node_indices
                for dof in ("UX", "UY")
            )
            if element.dof_indices != expected or any(i < 0 for i in expected):
                raise BackendError("INPUT_INVALID", "Plane connectivity and DOF mapping differ")
            mat = material[section.material_id]
            if mat.nu is None:
                raise BackendError("INPUT_INVALID", "Plane material requires Poisson ratio")
            try:
                plane = build_plane(
                    np.asarray([model.nodes[i].coordinates[:2] for i in element.node_indices]),
                    mat.E,
                    mat.nu,
                    section.thickness,
                    "plane-stress" if element.formulation == "plane-stress" else "plane-strain",
                )
            except BackendError as exc:
                raise BackendError(
                    exc.code, exc.message, f"/elements/{element.solver_index}"
                ) from None
            for i, row in enumerate(expected):
                for j, column in enumerate(expected):
                    value = plane.stiffness[i, j]
                    if value != 0:
                        rows.append(row)
                        columns.append(column)
                        data.append(float(value))
            planes[element.source_id] = plane
            plane_indices[element.source_id] = expected
            plane_analysis[element.analysis_id] = element.source_id
            continue
        if element.kind not in {"frame2d", "truss2d"}:
            raise BackendError("UNSUPPORTED_FEATURE", "Native engine requires 2D frames/trusses")
        frame = element.kind == "frame2d"
        if element.formulation != ("euler_bernoulli" if frame else "linear_axial"):
            raise BackendError("UNSUPPORTED_FEATURE", "Unsupported native element formulation")
        section = element.section
        if (frame and not isinstance(section, Frame2DSection)) or (
            not frame and not isinstance(section, Truss2DSection)
        ):
            raise BackendError("INPUT_INVALID", "Element section kind mismatch")
        assert isinstance(section, (Frame2DSection, Truss2DSection))
        if (
            section.material_id not in material
            or len(element.node_indices) != 2
            or len(set(element.node_indices)) != 2
            or any(not 0 <= i < len(model.nodes) for i in element.node_indices)
        ):
            raise BackendError("INPUT_INVALID", "Element material/connectivity is invalid")
        if len(element.dof_indices) != (6 if frame else 4) or any(
            not 0 <= i < n for i in element.dof_indices
        ):
            raise BackendError("INPUT_INVALID", "Element DOF indices are invalid")
        element_dofs = ("UX", "UY", "RZ") if frame else ("UX", "UY")
        expected = tuple(
            dof_indices.get((model.nodes[i].source_id, dof), -1)
            for i in element.node_indices
            for dof in element_dofs
        )
        if element.dof_indices != expected:
            raise BackendError("INPUT_INVALID", "Element connectivity and DOF mapping differ")
        if any(r != "RZ" for r in element.releases_i + element.releases_j) or (
            not frame and (element.releases_i or element.releases_j)
        ):
            raise BackendError("UNSUPPORTED_FEATURE", "Unsupported member release")
        EA = material[section.material_id].E * section.A
        EI = (
            material[section.material_id].E * section.Iz
            if isinstance(section, Frame2DSection)
            else None
        )
        L = element.measure
        a, b = (
            np.asarray(model.nodes[i].coordinates, dtype=np.float64) for i in element.node_indices
        )
        actual_length = float(np.linalg.norm(b - a))
        if actual_length <= 0 or not np.isclose(L, actual_length, rtol=1e-12, atol=0):
            raise BackendError("INPUT_INVALID", "Element measure differs from its geometry")
        k = frame_stiffness(L, EA, EI) if EI is not None else truss_stiffness(L, EA)
        c, s, z = element.local_axes[0]
        if abs(z) > 1e-12 or abs(c * c + s * s - 1) > 1e-12:
            raise BackendError("INPUT_INVALID", "Non-planar or invalid local axis")
        if not np.allclose(
            element.local_axes,
            ((float((b[0] - a[0]) / L), float((b[1] - a[1]) / L), 0), (-s, c, 0), (0, 0, 1)),
            rtol=0,
            atol=1e-12,
        ):
            raise BackendError("INPUT_INVALID", "Local axes differ from member connectivity")
        transform = transformation(c, s, frame)
        released = ((2,) if element.releases_i else ()) + ((5,) if element.releases_j else ())
        condensed = condense(k, released)
        global_k = transform.T @ condensed.stiffness @ transform
        _finite(global_k)
        for i, row in enumerate(element.dof_indices):
            for j, column in enumerate(element.dof_indices):
                if global_k[i, j] != 0:
                    rows.append(row)
                    columns.append(column)
                    data.append(float(global_k[i, j]))
        assembly = ElementAssembly(
            element.source_id, element.dof_indices, transform, condensed, L, EA, EI, element.kind
        )
        elements[element.source_id] = by_analysis[element.analysis_id] = assembly
    stiffness = coo_matrix((data, (rows, columns)), shape=(n, n), dtype=np.float64).tocsr()
    stiffness.sum_duplicates()
    stiffness.eliminate_zeros()
    q = {key: np.zeros((2, m), dtype=np.float64) for key in elements}
    pattern_index = {p.id: i for i, p in enumerate(model.patterns)}
    for load_index, load in enumerate(model.loads):
        if load.pattern_id not in pattern_index:
            raise BackendError("INPUT_INVALID", "Unknown compiled load pattern")
        factor = factors[pattern_index[load.pattern_id]]
        if load.kind == "nodal":
            for index, value in load.nodal_values:
                if not 0 <= index < n:
                    raise BackendError("INPUT_INVALID", "Nodal load DOF index is invalid")
                loads[index] += value * factor
        elif load.kind == "uniform_frame" and load.target_analysis_id in by_analysis:
            if load.coordinate_system != "local" or abs(load.values[2]) > 1e-14:
                raise BackendError(
                    "UNSUPPORTED_FEATURE", "Expected compiled local planar member load"
                )
            target_element = by_analysis[load.target_analysis_id]
            if target_element.kind == "truss2d" and load.values[1] != 0:
                raise BackendError(
                    "UNSUPPORTED_FEATURE", "Transverse distributed truss load is unsupported"
                )
            q[target_element.source_id] += (
                np.asarray(load.values[:2], dtype=np.float64)[:, None] * factor
            )
        elif load.kind == "body_force" and load.target_analysis_id in plane_analysis:
            if load.coordinate_system != "global" or load.values[2] != 0:
                raise BackendError("UNSUPPORTED_FEATURE", "Plane body force must lie in global XY")
            key = plane_analysis[load.target_analysis_id]
            vector = planes[key].body_load(np.asarray(load.values[:2], dtype=np.float64))
            loads[list(plane_indices[key])] += vector[:, None] * factor
        elif load.kind == "edge_traction" and load.target_analysis_id in plane_analysis:
            if load.edge is None or load.coordinate_system != "global" or load.values[2] != 0:
                raise BackendError("INPUT_INVALID", "Invalid compiled plane edge traction")
            key = plane_analysis[load.target_analysis_id]
            try:
                vector = planes[key].edge_load(load.edge, np.asarray(load.values[:2]))
            except BackendError as exc:
                raise BackendError(
                    exc.code, exc.message, f"/compiled/loads/{load_index}/edge"
                ) from None
            loads[list(plane_indices[key])] += vector[:, None] * factor
        else:
            raise BackendError("UNSUPPORTED_FEATURE", "Unsupported native load")
    traction_ids = {load.source_id for load in model.loads}
    for index, traction in enumerate(edge_tractions):
        if (
            traction.id in traction_ids
            or traction.pattern_id not in pattern_index
            or traction.element_id not in planes
        ):
            raise BackendError(
                "INPUT_INVALID",
                "Duplicate traction ID or missing plane/pattern reference",
                f"/edge_tractions/{index}",
            )
        traction_ids.add(traction.id)
        key = traction.element_id
        try:
            vector = planes[key].edge_load(traction.edge, np.asarray(traction.traction))
        except BackendError as exc:
            raise BackendError(exc.code, exc.message, f"/edge_tractions/{index}") from None
        loads[list(plane_indices[key])] += (
            vector[:, None] * factors[pattern_index[traction.pattern_id]]
        )
    full_loads: dict[str, Array] = {}
    for key, assembly in elements.items():
        original = uniform_load(assembly.length, q[key], assembly.kind == "frame2d")
        full_loads[key] = original
        loads[list(assembly.indices)] += assembly.transform.T @ assembly.condensation.loads(
            original
        )
    _finite(stiffness.data, loads)
    return AssembledSystem(stiffness, loads, cases, fixed, free, elements, q, full_loads, planes)


def solve(
    model: AnalysisModel,
    case_ids: tuple[str, ...] | None = None,
    *,
    condition_limit: float = 1e12,
    residual_tolerance: float = 1e-8,
    edge_tractions: tuple[EdgeTraction, ...] = (),
) -> NativeSolution:
    """No cross-request factor cache. One identical K/boundary system serves this batch only."""
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _solve(model, case_ids, condition_limit, residual_tolerance, edge_tractions)
    except (FloatingPointError, OverflowError):
        raise BackendError(
            "NONFINITE_RESULT", "Numerical arithmetic overflow or non-finite value"
        ) from None


def _solve(
    model: AnalysisModel,
    case_ids: tuple[str, ...] | None,
    condition_limit: float,
    residual_tolerance: float,
    edge_tractions: tuple[EdgeTraction, ...],
) -> NativeSolution:
    if not 1e4 <= condition_limit <= 1e12 or not 1e-14 <= residual_tolerance <= 1e-8:
        raise BackendError("INPUT_INVALID", "Numerical diagnostic thresholds are outside limits")
    if model.body_reduction is not None:
        raise BackendError("BODY_OFFLINE_ONLY", "Use the explicit offline Body path")
    if model.diaphragm_reduction is not None:
        raise BackendError("DIAPHRAGM_OFFLINE_ONLY", "Use the explicit offline diaphragm path")
    if model.equal_reduction is not None:
        raise BackendError("EQUAL_OFFLINE_ONLY", "Use the explicitly verified offline Equal path")
    assembled = assemble_system(model, case_ids, edge_tractions)
    stiffness, loads = assembled.stiffness, assembled.loads
    cases, fixed, free = assembled.cases, assembled.fixed, assembled.free
    n, m = loads.shape
    displacement = np.zeros((n, m), dtype=np.float64)
    for index in fixed:
        prescribed = model.dof_map.entries[index].prescribed_value
        assert prescribed is not None
        displacement[index] = prescribed
    reduced = stiffness[list(free)][:, list(free)].tocsc()
    signature = hashlib.sha256()
    signature.update(np.asarray([n, len(free), *fixed], dtype=np.int64).tobytes())
    for array in (reduced.data, reduced.indices, reduced.indptr, np.asarray(free, dtype=np.int64)):
        signature.update(array.tobytes())
    condition, count = 1.0, 0
    if free:
        rhs = loads[list(free)] - stiffness[list(free)][:, list(fixed)] @ displacement[list(fixed)]
        displacement[list(free)], condition = solve_reduced(reduced, rhs, condition_limit)
        count = 1
    reactions = np.asarray(stiffness @ displacement - loads, dtype=np.float64)
    _finite(displacement, reactions)
    recovered = recover_assembled(assembled, displacement)
    diagnostics = _diagnostics(
        model, stiffness, loads, displacement, reactions, free, fixed, residual_tolerance
    )
    return NativeSolution(
        stiffness,
        loads,
        displacement,
        reactions,
        cases,
        recovered,
        diagnostics,
        condition,
        "sha256:" + signature.hexdigest(),
        count,
        assembled.planes,
    )


def solve_reduced(matrix: Any, rhs: Array, condition_limit: float) -> tuple[Array, float]:
    """Shared scaled sparse LU; transformations must supply the actual reduced RHS."""
    diagonal = matrix.diagonal()
    if np.any(diagonal <= 0) or not np.isfinite(diagonal).all():
        raise BackendError("NUMERICAL_INSTABILITY", "Free DOF has no positive stiffness")
    scale = 1 / np.sqrt(diagonal)
    scaled = (diags(scale) @ matrix @ diags(scale)).tocsc()
    try:
        lu = splu(scaled, permc_spec="COLAMD")
        if np.min(np.abs(lu.U.diagonal())) <= 100 * np.finfo(np.float64).eps:
            raise BackendError("NUMERICAL_INSTABILITY", "Near-zero scaled factorization pivot")
        inverse = LinearOperator(
            scaled.shape,
            matvec=lu.solve,
            rmatvec=lambda v: lu.solve(v, trans="T"),
            dtype=np.float64,
        )
        condition = float(norm(scaled, 1) * onenormest(inverse))
        if not np.isfinite(condition) or condition > condition_limit:
            raise BackendError("NUMERICAL_INSTABILITY", "Scaled condition estimate exceeds limit")
        solution = scale[:, None] * lu.solve(scale[:, None] * rhs)
        _finite(solution)
        return solution, condition
    except (RuntimeError, np.linalg.LinAlgError):
        raise BackendError(
            "NUMERICAL_INSTABILITY", "Sparse factorization failed; system may be singular"
        ) from None


def recover_assembled(
    assembled: AssembledSystem, displacement: Array
) -> dict[str, ElementResponse]:
    """Recover original member fields after any verified global transformation."""
    recovered: dict[str, ElementResponse] = {}
    for key, assembly in assembled.elements.items():
        local = assembly.transform @ displacement[list(assembly.indices)]
        local = assembly.condensation.recover(local, assembled.full_loads[key])
        end = assembly.condensation.original @ local - assembled.full_loads[key]
        _finite(local, end)
        recovered[key] = ElementResponse(
            local,
            end,
            assembled.distributed[key],
            assembly.length,
            assembly.EA,
            assembly.EI,
            assembly.kind,
            assembly.condensation.original,
            assembled.full_loads[key],
            assembly.condensation.loads(assembled.full_loads[key]),
        )
    return recovered


def _diagnostics(
    model: AnalysisModel,
    stiffness: Any,
    loads: Array,
    u: Array,
    reactions: Array,
    free: tuple[int, ...],
    fixed: tuple[int, ...],
    tolerance: float,
) -> tuple[CaseDiagnostics, ...]:
    # Componentwise accumulation/matvec roundoff, in each DOF's conjugate unit.
    # Keep reported observations unchanged. Only reject an excess beyond this
    # arithmetic error bound; relative error alone is undefined at a zero action.
    operations = np.diff(stiffness.indptr).astype(np.float64) + 2
    for element in model.elements:
        operations[list(element.dof_indices)] += len(element.dof_indices)
    fixed_set = set(fixed)
    epsilon = np.finfo(np.float64).eps
    gamma = 2 * epsilon * operations / (1 - 2 * epsilon * operations)
    absolute_stiffness = abs(stiffness)
    coordinates = {n.source_id: n.coordinates for n in model.nodes}
    origin = model.nodes[0].coordinates
    values = []
    for case in range(loads.shape[1]):
        f, d, r = loads[:, case], u[:, case], reactions[:, case]
        denominator = max(float(np.max(np.abs(f))), float(np.max(np.abs(stiffness @ d))), 1e-30)
        residual = float(np.max(np.abs(r[list(free)]))) / denominator if free else 0.0
        action_roundoff = gamma * (absolute_stiffness @ np.abs(d))
        residual_excess = (
            float(np.max(np.maximum(np.abs(r[list(free)]) - action_roundoff[list(free)], 0)))
            / denominator
            if free
            else 0.0
        )
        actions = f.copy()
        actions[list(fixed)] += r[list(fixed)]
        result = np.zeros(3, dtype=np.float64)
        magnitude = np.zeros(3, dtype=np.float64)
        balance_roundoff = np.zeros(3, dtype=np.float64)
        for entry in model.dof_map.entries:
            x, y, _ = coordinates[entry.node_id]
            value = actions[entry.index]
            term = np.array(
                (value, 0, -(y - origin[1]) * value)
                if entry.dof == "UX"
                else ((0, value, (x - origin[0]) * value) if entry.dof == "UY" else (0, 0, value))
            )
            result += term
            magnitude += np.abs(term)
            if entry.index in fixed_set:
                bound = action_roundoff[entry.index]
                balance_roundoff += (
                    [bound, 0, abs(y - origin[1]) * bound]
                    if entry.dof == "UX"
                    else [0, bound, abs(x - origin[0]) * bound]
                    if entry.dof == "UY"
                    else [0, 0, bound]
                )
        extent = max(
            (
                float(np.hypot(n.coordinates[0] - origin[0], n.coordinates[1] - origin[1]))
                for n in model.nodes
            ),
            default=1.0,
        )
        references = np.array([denominator, denominator, denominator * max(1.0, extent)])
        balance = float(np.max(np.abs(result) / np.maximum(magnitude, references)))
        energy = float(0.5 * d @ (stiffness @ d))
        work = float(d @ f)
        prescribed = float(d[list(fixed)] @ r[list(fixed)])
        defect = abs(2 * energy - work - prescribed) / max(
            abs(2 * energy), abs(work), abs(prescribed), 1e-30
        )
        energy_roundoff = float(np.abs(d) @ action_roundoff) + 4 * epsilon * len(d) * (
            float(np.sum(np.abs(d * (stiffness @ d))))
            + float(np.sum(np.abs(d * f)))
            + float(np.sum(np.abs(d[list(fixed)] * r[list(fixed)])))
        )
        defect_excess = max(0.0, abs(2 * energy - work - prescribed) - energy_roundoff) / max(
            abs(2 * energy), abs(work), abs(prescribed), 1e-30
        )
        balance_excess = float(
            np.max(
                np.maximum(np.abs(result) - balance_roundoff, 0) / np.maximum(magnitude, references)
            )
        )
        if residual_excess > tolerance or balance_excess > tolerance or defect_excess > tolerance:
            raise BackendError(
                "NUMERICAL_RESIDUAL_FAILED", "Numerical residual/equilibrium/energy check failed"
            )
        values.append(
            CaseDiagnostics(
                residual,
                (float(result[0]), float(result[1]), float(result[2])),
                balance,
                energy,
                work,
                prescribed,
                defect,
            )
        )
    return tuple(values)
