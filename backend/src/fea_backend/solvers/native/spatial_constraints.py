"""Sparse spatial affine solve and exact physical support/MPC action recovery."""

from typing import Any

import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import splu

from fea_backend.domain.spatial_connections import SpatialConstraintCase, SpatialReduction
from fea_backend.errors import BackendError
from fea_backend.solvers.native.kernel import solve_reduced


def matrices(reduction: SpatialReduction) -> tuple[Any, Any]:
    n, q = len(reduction.rows), len(reduction.representatives)
    T = coo_matrix(
        (
            [t.coefficient for row in reduction.rows for t in row],
            (
                [i for i, row in enumerate(reduction.rows) for _ in row],
                [t.column for row in reduction.rows for t in row],
            ),
        ),
        shape=(n, q),
    ).tocsr()
    A = coo_matrix(
        (
            [t.coefficient for e in reduction.equations for t in e.terms],
            (
                [i for i, e in enumerate(reduction.equations) for _ in e.terms],
                [t.index for e in reduction.equations for t in e.terms],
            ),
        ),
        shape=(len(reduction.equations), n),
    ).tocsr()
    return T, A


def congruent(matrix: Any, reduction: SpatialReduction) -> Any:
    T, _ = matrices(reduction)
    return (T.T @ matrix @ T).tocsr()


def solve(
    K: Any,
    f: Any,
    cases: tuple[str, ...],
    reduction: SpatialReduction,
    dofs: tuple[str, ...],
    condition_limit: float,
) -> tuple[Any, float, int, tuple[SpatialConstraintCase, ...], Any]:
    T, A = matrices(reduction)
    u0 = np.asarray(reduction.offsets)[:, None]
    q = len(reduction.representatives)
    condition, count = 1.0, 0
    u = np.repeat(u0, len(cases), axis=1)
    if q:
        Kr = (T.T @ K @ T).tocsc()
        rhs = np.asarray(T.T @ (f - K @ u0))
        solution, condition = solve_reduced(Kr, rhs, condition_limit)
        u += T @ solution
        count = 1
    residual = np.asarray(K @ u - f)
    m = len(reduction.equations)
    lambdas = np.zeros((m, len(cases)))
    if m:
        variables = np.array(
            [1 / reduction.rotation_length_scale if d.startswith("R") else 1.0 for d in dofs]
        )
        scaled = A @ diags(variables)
        norm = np.asarray(abs(scaled).max(axis=1).toarray()).ravel()
        scale = 1 / norm
        pivot = (diags(scale) @ scaled[:, list(reduction.pivots)]).tocsc()
        try:
            multiplier = splu(pivot.T.tocsc()).solve(
                variables[list(reduction.pivots), None] * residual[list(reduction.pivots)]
            )
        except RuntimeError as exc:
            raise BackendError(
                "MPC_RANK_DEFICIENT", "Spatial constraint pivot system is singular"
            ) from exc
        lambdas = scale[:, None] * multiplier
    supports = np.asarray(A[: reduction.support_count].T @ lambdas[: reduction.support_count])
    actions = np.asarray(A[reduction.support_count :].T @ lambdas[reduction.support_count :])
    if not np.isfinite(u).all() or not np.isfinite(lambdas).all():
        raise BackendError("NONFINITE_RESULT", "Nonfinite spatial constrained solve")
    records = tuple(
        SpatialConstraintCase(
            case_id=case,
            support_reactions=tuple(supports[:, i]),
            constraint_actions=tuple(actions[:, i]),
            multipliers=tuple(lambdas[:, i]),
        )
        for i, case in enumerate(cases)
    )
    return u, condition, count, records, T
