"""Experimental accessible mass from a supplied physical factor M = F F.T.

No factor is inferred from an unverified mass matrix; no production routing.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.sparse import csc_matrix
from scipy.sparse.linalg import LinearOperator, lsmr

from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel
from fea_backend.solvers.native.elements import Array


@dataclass(frozen=True)
class MassRange:
    accessible_mass: Array
    residuals: Array
    iterations: tuple[int, ...]
    condition_estimates: tuple[float, ...]
    factor_nnz: int


def factor_accessible_mass(
    factor: Any,
    excitation: Array,
    *,
    tolerance: float = 1e-9,
    maxiter: int = 1000,
    max_nnz: int = 200_000,
    cancelled: Any = None,
) -> MassRange:
    """Compute ||F^+ b||² for at most three reduced excitation columns.

    Caller supplies F with reduced mass F F.T and b = T.T M r. This
    component does not certify the factor's FE provenance or finite-mode rank.
    """
    check_cancel(cancelled)
    if np.iscomplexobj(factor) or np.iscomplexobj(excitation):
        raise BackendError("SPARSE_MASS_INVALID", "Real factor and excitation required")
    F = csc_matrix(factor, dtype=float, copy=True)
    F.sum_duplicates()
    F.eliminate_zeros()
    b = np.asarray(excitation, dtype=float)
    if (
        not 1 <= F.shape[0] <= 1200
        or not 1 <= F.shape[1] <= 2400
        or b.ndim != 2
        or b.shape[0] != F.shape[0]
        or not 1 <= b.shape[1] <= 3
        or F.nnz > max_nnz
        or maxiter < 1
        or not 1e-12 <= tolerance <= 1e-5
    ):
        raise BackendError("SPARSE_MASS_BUDGET", "Invalid dimensions or range-solve budget")
    if not np.isfinite(F.data).all() or not np.isfinite(b).all():
        raise BackendError("SPARSE_MASS_INVALID", "Nonfinite factor or excitation")
    # Uniform normalization preserves the minimum-norm metric of factor columns.
    scale = float(np.max(np.abs(F.data))) if F.nnz else 1.0
    A = F / scale

    def forward(x: Array) -> Array:
        check_cancel(cancelled)
        return np.asarray(A @ x)

    def transpose(x: Array) -> Array:
        check_cancel(cancelled)
        return np.asarray(A.T @ x)

    operator = LinearOperator(A.shape, matvec=forward, rmatvec=transpose, dtype=float)
    values, errors, iterations, conditions = [], [], [], []
    for rhs in b.T:
        check_cancel(cancelled)
        rhs_norm = float(np.linalg.norm(rhs))
        if not np.isfinite(rhs_norm) or (rhs_norm == 0 and np.any(rhs != 0)):
            raise BackendError("SPARSE_MASS_INVALID", "Excitation norm exceeds numerical range")
        if rhs_norm == 0:
            values.append(0.0)
            errors.append(0.0)
            iterations.append(0)
            conditions.append(0.0)
            continue
        solution = lsmr(
            operator,
            rhs / rhs_norm,
            atol=tolerance,
            btol=tolerance,
            conlim=1 / tolerance,
            maxiter=maxiter,
        )
        z, stop, count, condition = solution[0], solution[1], solution[2], solution[6]
        error = float(np.linalg.norm(A @ z - rhs / rhs_norm))
        with np.errstate(over="ignore", invalid="ignore"):
            value = float(np.sum((z * (rhs_norm / scale)) ** 2))
        if (
            stop not in (0, 1, 2, 4, 5)
            or not np.isfinite([error, value, condition]).all()
            or value <= 0
            or error > tolerance
            or condition > 1 / tolerance
        ):
            raise BackendError(
                "SPARSE_MASS_RANGE_UNRESOLVED",
                "Mass-factor range solve failed; no accessible mass returned",
            )
        values.append(value)
        errors.append(error)
        iterations.append(int(count))
        conditions.append(float(condition))
    check_cancel(cancelled)
    return MassRange(
        np.asarray(values), np.asarray(errors), tuple(iterations), tuple(conditions), F.nnz
    )
