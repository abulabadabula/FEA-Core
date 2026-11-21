"""Explicit offline Equal path: assemble once, transform once, recover original DOFs."""

import json
from pathlib import Path

import numpy as np

from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.equal_results import EqualCaseResult, EqualSolveRequest, EqualSolveResult
from fea_backend.domain.numerics import SparseMatrix
from fea_backend.domain.serialization import canonical_bytes, content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.adapter import NativeAdapter
from fea_backend.solvers.native.equal_transform import (
    recover_actions,
    transform_square,
    transformation,
)
from fea_backend.solvers.native.kernel import (
    NativeSolution,
    assemble_system,
    recover_assembled,
    solve_reduced,
)
from fea_backend.solvers.native.raw_members import member_results


def implementation_hash() -> str:
    root = Path(__file__).resolve().parents[2]
    paths = (
        "solvers/native/equal.py",
        "solvers/native/equal_transform.py",
        "solvers/native/kernel.py",
        "solvers/native/elements.py",
        "solvers/native/plane_elements.py",
        "solvers/native/raw_members.py",
        "solvers/native/adapter.py",
        "solvers/native/version.py",
        "preprocessing/compiler.py",
        "preprocessing/equal.py",
        "preprocessing/validation.py",
        "preprocessing/geometry.py",
        "domain/equal.py",
        "domain/equal_results.py",
        "domain/compilation.py",
        "domain/contracts.py",
        "domain/models.py",
        "domain/numerics.py",
        "domain/serialization.py",
    )
    return digest(b"".join(p.encode() + b"\0" + (root / p).read_bytes() + b"\0" for p in paths))


def request_hash(request: EqualSolveRequest) -> str:
    value = request.model_dump(mode="json")
    value["model"] = json.loads(canonical_bytes(request.model))["model"]
    return digest(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode()
    )


def compiled_request(request: EqualSolveRequest) -> tuple[AnalysisModel, tuple[str, ...]]:
    if request.compiler.constraint_policy not in {"equal_2d_offline", "equal_2d"}:
        raise BackendError(
            "EQUAL_POLICY_REQUIRED", "Offline Equal requires its explicit compiler policy"
        )
    if (
        not request.model.constraints
        or request.model.load_combinations
        or any(c.kind != "linear_static" for c in request.model.load_cases)
    ):
        raise BackendError(
            "UNSUPPORTED_FEATURE",
            "Offline Equal requires Equal constraints and linear static cases without combinations",
        )
    result = compile_model(
        request.model,
        CompileRequest(
            revision_id=request.revision_id,
            revision_hash=content_hash(request.model),
            settings=request.compiler,
        ),
    )
    if result.model is None:
        first = next(i for i in result.report.issues if i.severity == "error")
        raise BackendError(first.code, first.message, first.pointer)
    cases = (
        request.case_ids
        if request.case_ids is not None
        else tuple(c.id for c in result.model.cases)
    )
    if not cases or len(set(cases)) != len(cases) or len(cases) > 32:
        raise BackendError("INPUT_INVALID", "Offline Equal needs 1..32 distinct static cases")
    known = {c.id for c in result.model.cases}
    if not set(cases) <= known:
        raise BackendError("REFERENCE_NOT_FOUND", "Unknown Equal case")
    if len(cases) * len(result.model.elements) * request.member_stations > 100_000:
        raise BackendError("MPC_RESOURCE_LIMIT", "Offline Equal member sample budget exceeded")
    if len(cases) * len(result.model.elements) * max(1, len(result.model.loads)) > 1_000_000:
        raise BackendError("MPC_RESOURCE_LIMIT", "Offline Equal quality work budget exceeded")
    return result.model, cases


def sparse_data(matrix: object) -> SparseMatrix:
    from scipy.sparse import csr_matrix

    value = csr_matrix(matrix, dtype=np.float64)
    value.sum_duplicates()
    value.sort_indices()
    value.eliminate_zeros()
    return SparseMatrix(
        size=value.shape[0],
        indptr=tuple(int(v) for v in value.indptr),
        indices=tuple(int(v) for v in value.indices),
        data=tuple(float(v) for v in value.data),
    )


def solve_equal(request: EqualSolveRequest) -> EqualSolveResult:
    request = EqualSolveRequest.model_validate_json(request.model_dump_json())
    NativeAdapter().initialize()
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _solve_equal(request)
    except (FloatingPointError, OverflowError):
        raise BackendError("NONFINITE_RESULT", "Nonfinite Equal arithmetic") from None


def _solve_equal(request: EqualSolveRequest) -> EqualSolveResult:
    model, cases = compiled_request(request)
    reduction = model.equal_reduction
    assert reduction is not None
    assembled = assemble_system(model, cases)
    t = transformation(reduction)
    kr = transform_square(assembled.stiffness, reduction)
    offset = np.asarray(reduction.offsets, dtype=np.float64)[:, None]
    rhs = np.asarray(t.T @ (assembled.loads - assembled.stiffness @ offset), dtype=np.float64)
    q = np.zeros_like(rhs)
    condition = 1.0
    if q.shape[0]:
        q, condition = solve_reduced(kr, rhs, request.condition_limit)
    u = np.asarray(t @ q + offset, dtype=np.float64)
    residual = np.asarray(assembled.stiffness @ u - assembled.loads)
    projected = np.asarray(t.T @ residual)
    scale = max(
        float(np.max(np.abs(assembled.loads), initial=0)),
        float(np.max(np.abs(assembled.stiffness @ u), initial=0)),
        1e-30,
    )
    if float(np.max(np.abs(projected), initial=0)) > request.residual_tolerance * scale:
        raise BackendError(
            "NUMERICAL_RESIDUAL", "Equal projected residual exceeds requested tolerance"
        )
    constraint, support, multipliers = recover_actions(reduction, residual, assembled.fixed)
    if any(not np.isfinite(v).all() for v in (u, q, residual, constraint, support, multipliers)):
        raise BackendError("NONFINITE_RESULT", "Nonfinite Equal solution or forces")
    signature = digest(
        kr.data.tobytes()
        + kr.indices.tobytes()
        + kr.indptr.tobytes()
        + reduction.model_dump_json().encode()
    )
    recovered = recover_assembled(assembled, u)
    internal = NativeSolution(
        assembled.stiffness,
        assembled.loads,
        u,
        residual,
        cases,
        recovered,
        (),
        condition,
        signature,
        1 if q.shape[0] else 0,
    )
    result = EqualSolveResult(
        implementation_hash=implementation_hash(),
        request_hash=request_hash(request),
        revision_hash=model.revision_hash,
        compiled_hash=model.compiled_hash,
        reduction=reduction,
        dof_map=model.dof_map,
        nodes=model.nodes,
        stiffness=sparse_data(assembled.stiffness),
        reduced_stiffness=sparse_data(kr) if q.shape[0] else None,
        cases=tuple(
            EqualCaseResult(
                case_id=case,
                displacements=tuple(u[:, j]),
                reduced_displacements=tuple(q[:, j]),
                applied_loads=tuple(assembled.loads[:, j]),
                support_reactions=tuple(support[:, j]),
                constraint_forces=tuple(constraint[:, j]),
                equation_multipliers=tuple(multipliers[:, j]),
            )
            for j, case in enumerate(cases)
        ),
        members=member_results(model, internal, request.member_stations),
        condition_estimate=condition,
        factorizations=1 if q.shape[0] else 0,
        factorization_key=signature,
    )

    if len(result.model_dump_json().encode()) > 67_108_864:
        raise BackendError("MPC_RESOURCE_LIMIT", "Offline Equal raw result exceeds 64 MiB")
    return result
