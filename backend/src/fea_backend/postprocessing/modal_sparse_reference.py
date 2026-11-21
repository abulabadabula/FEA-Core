"""Experimental sparse spectral/range reference; not a production quality gate.

Shifted inertia checks ordered eigenvalue intervals without an eigensolver.
Numerical bounds include rounding allowances, not formal interval certification.
"""

from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import numpy as np
from scipy.sparse import coo_matrix, csc_matrix, diags, eye
from scipy.sparse.linalg import spsolve_triangular

from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal_sparse_inverse_bound import (
    exact_factor_inverse_norm,
    exact_shift_residual,
)
from fea_backend.solvers.native.advanced3d.common import check_cancel
from fea_backend.solvers.native.elements import Array


@dataclass(frozen=True)
class SparseReference:
    finite_modes: int
    accessible_mass: Array
    accessible_error_bound: Array
    brackets: tuple[tuple[float, float, int, int], ...]
    factorizations: int
    max_factor_nnz: int
    matrix_nnz: int


def _norm(matrix: Any) -> float:
    return float(abs(matrix).sum(axis=1).max())


def _gamma(operations: int) -> float:
    value = operations * np.finfo(float).eps
    return value / (1 - value)


def _exact_reconstruction_residual(H: Any, L: Any, D: Any, cancelled: Any) -> float:
    """Upward float bound for the exact residual of stored binary sparse factors.

    Fraction(float) preserves the binary value, not a decimal approximation.
    Only sparse entries are accumulated; work/storage and polling stay bounded.
    This certifies this residual calculation, not the whole inertia procedure.
    """
    H, L, D = H.tocsr(), L.tocsc(), D.tocoo()
    counts = np.diff(L.indptr).astype(np.int64)
    work = (
        H.nnz
        + L.nnz
        + D.nnz
        + 4
        * sum(
            int(counts[a]) * int(counts[b])
            for a, b, value in zip(D.row, D.col, D.data, strict=True)
            if value
        )
    )
    if work > 1_000_000 or H.nnz > 200_000:
        raise BackendError("MODAL_SPARSE_REFERENCE_BUDGET", "Exact reconstruction work exceeded")
    zero = Fraction()
    rows = [
        {
            int(j): Fraction(float(v))
            for j, v in zip(
                H.indices[H.indptr[i] : H.indptr[i + 1]],
                H.data[H.indptr[i] : H.indptr[i + 1]],
                strict=True,
            )
        }
        for i in range(H.shape[0])
    ]
    columns = [
        [
            (int(j), Fraction(float(v)))
            for j, v in zip(
                L.indices[L.indptr[i] : L.indptr[i + 1]],
                L.data[L.indptr[i] : L.indptr[i + 1]],
                strict=True,
            )
        ]
        for i in range(L.shape[1])
    ]
    slots = sum(len(row) for row in rows)
    for a, b, scalar in zip(D.row, D.col, D.data, strict=True):
        check_cancel(cancelled)
        if not scalar:
            continue
        d = Fraction(float(scalar))
        for i, left in columns[a]:
            check_cancel(cancelled)
            weighted, row = left * d, rows[i]
            for j, right in columns[b]:
                previous = row.get(j, zero)
                value = previous - weighted * right
                if value:
                    if j not in row:
                        slots += 1
                    row[j] = value
                elif j in row:
                    del row[j]
                    slots -= 1
                if slots > 200_000:
                    raise BackendError(
                        "MODAL_SPARSE_REFERENCE_BUDGET", "Exact residual storage exceeded"
                    )
    exact = max((sum((abs(v) for v in row.values()), zero) for row in rows), default=zero)
    try:
        bound = float(exact)
    except OverflowError as exc:
        raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Residual overflow") from exc
    if not np.isfinite(bound):
        raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Residual overflow")
    if Fraction(bound) < exact:
        bound = float(np.nextafter(bound, np.inf))
    if not np.isfinite(bound) or Fraction(bound) < exact:
        raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Residual rounding unresolved")
    return bound


def _symmetric_blocks(matrix: Any, budget: int, cancelled: Any) -> tuple[Any, Any, Any, Any, int]:
    """Complete symmetric pivoting; dense arithmetic is restricted to 1/2 pivots."""
    A = matrix.tocsr()
    n = A.shape[0]
    if A.nnz > budget or not np.isfinite(A.data).all():
        raise BackendError("MODAL_SPARSE_REFERENCE_BUDGET", "Invalid or oversized pivot workspace")
    S = {
        i: dict(
            zip(
                A.indices[A.indptr[i] : A.indptr[i + 1]].tolist(),
                A.data[A.indptr[i] : A.indptr[i + 1]].tolist(),
                strict=True,
            )
        )
        for i in range(n)
    }
    lr, lc, lv, dr, dc, dv, iv = [], [], [], [], [], [], []
    order: list[int] = []
    negative, work = 0, 0
    alpha = (1 + np.sqrt(17)) / 8
    while S:
        check_cancel(cancelled)
        work += sum(len(row) for row in S.values())
        if work > 1_000_000:
            raise BackendError("MODAL_SPARSE_REFERENCE_BUDGET", "Symmetric pivot work exceeded")
        diagonal = max(S, key=lambda i: (abs(S[i].get(i, 0)), -i))
        off, pair = 0.0, (diagonal, diagonal)
        for i, row in S.items():
            for j, value in row.items():
                if j > i and abs(value) > off:
                    off, pair = abs(value), (i, j)
        if abs(S[diagonal].get(diagonal, 0)) >= alpha * off:
            pivots = [diagonal]
        else:
            pivots = list(pair)
        D = np.array([[S[i].get(j, 0.0) for j in pivots] for i in pivots])
        if not np.isfinite(D).all():
            raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Nonfinite symmetric pivot")
        try:
            inverse = np.linalg.inv(D)
        except np.linalg.LinAlgError as exc:
            raise BackendError(
                "MODAL_SPARSE_REFERENCE_UNRESOLVED", "Singular symmetric pivot"
            ) from exc
        if not np.isfinite(inverse).all():
            raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Nonfinite symmetric pivot")
        if len(pivots) == 2:
            if np.linalg.det(D) >= 0:
                raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Ambiguous block inertia")
            negative += 1  # off-diagonal pivot dominates both diagonals: one of each sign
        else:
            negative += int(D[0, 0] < 0)
        start = len(order)
        neighbors = sorted(set().union(*(S[i].keys() for i in pivots)) - set(pivots))
        work += len(neighbors) ** 2 * len(pivots)
        if work > 1_000_000:
            raise BackendError("MODAL_SPARSE_REFERENCE_BUDGET", "Schur update work exceeded")
        R = np.array([[S[i].get(j, 0.0) for j in pivots] for i in neighbors]).reshape(
            len(neighbors), len(pivots)
        )
        multipliers = R @ inverse
        if not np.isfinite(multipliers).all():
            raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Nonfinite Schur multipliers")
        for local, i in enumerate(pivots):
            lr.append(i)
            lc.append(start + local)
            lv.append(1.0)
            for other in range(len(pivots)):
                dr.append(start + local)
                dc.append(start + other)
                dv.append(float(D[local, other]))
                iv.append(float(inverse[local, other]))
        for row_index, i in enumerate(neighbors):
            check_cancel(cancelled)
            for col in range(len(pivots)):
                if multipliers[row_index, col] != 0:
                    lr.append(i)
                    lc.append(start + col)
                    lv.append(float(multipliers[row_index, col]))
            for column in range(row_index, len(neighbors)):
                j = neighbors[column]
                value = S[i].get(j, 0.0) - float(multipliers[row_index] @ R[column])
                if not np.isfinite(value):
                    raise BackendError(
                        "MODAL_SPARSE_REFERENCE_UNRESOLVED", "Nonfinite Schur update"
                    )
                if value:
                    S[i][j] = S[j][i] = value
                else:
                    S[i].pop(j, None)
                    S[j].pop(i, None)
        for i in pivots:
            for j in list(S[i]):
                if j in S and j not in pivots:
                    S[j].pop(i, None)
            del S[i]
        order.extend(pivots)
        if 2 * len(lv) + 2 * len(dv) > budget or sum(len(row) for row in S.values()) > budget:
            raise BackendError("MODAL_SPARSE_REFERENCE_BUDGET", "Symmetric factor storage exceeded")
    p = np.asarray(order)
    L = coo_matrix((lv, (lr, lc)), shape=(n, n)).tocsr()[p, :].tocsc()
    block = coo_matrix((dv, (dr, dc)), shape=(n, n)).tocsc()
    block_inverse = coo_matrix((iv, (dr, dc)), shape=(n, n)).tocsc()
    return p, L, block, block_inverse, negative


def sparse_modal_reference(
    stiffness: Any,
    mass: Any,
    excitation: Array,
    eigenvalues: Array,
    *,
    tolerance: float = 1e-8,
    max_factorizations: int = 67,
    max_factor_nnz: int = 200_000,
    cancelled: Any = None,
) -> SparseReference:
    """Check at most 32 reported lowest eigenvalues and three mass directions.

    Inputs are independently rebuilt reduced K/M/b, not solver factors/metrics.
    Shapes/residuals/orthogonality and publication binding remain separate duties.
    """
    check_cancel(cancelled)
    if any(np.iscomplexobj(v) for v in (stiffness, mass, excitation, eigenvalues)):
        raise BackendError("MODAL_SPARSE_REFERENCE_INVALID", "Real reference inputs required")
    K, M = csc_matrix(stiffness, dtype=float, copy=True), csc_matrix(mass, dtype=float, copy=True)
    for matrix in (K, M):
        matrix.sum_duplicates()
        matrix.eliminate_zeros()
    b, values = np.asarray(excitation, dtype=float), np.asarray(eigenvalues, dtype=float)
    n = K.shape[0]
    if (
        not 1 <= n <= 1200
        or K.shape != (n, n)
        or M.shape != K.shape
        or b.shape != (n, 3)
        or values.ndim != 1
        or not 1 <= len(values) <= 32
        or K.nnz + M.nnz > 200_000
        or not 1 <= max_factor_nnz <= 200_000
        or not 2 * len(values) + 3 <= max_factorizations <= 67
        or not 1e-12 <= tolerance <= 1e-5
    ):
        raise BackendError("MODAL_SPARSE_REFERENCE_BUDGET", "Reference budget exceeded")
    if (
        any(not np.isfinite(v).all() for v in (K.data, M.data, b, values))
        or np.any(K.diagonal() <= 0)
        or np.any(M.diagonal() < 0)
        or np.any(values <= 0)
        or np.any(np.diff(values) < 0)
        or (K - K.T).nnz
        or (M - M.T).nnz
    ):
        raise BackendError("MODAL_SPARSE_REFERENCE_INVALID", "Invalid reference matrices/values")
    used, peak_fill = 0, 0

    def inertia(H: Any, extra_error: float = 0.0) -> tuple[int, float, Any]:
        nonlocal used, peak_fill
        check_cancel(cancelled)
        used += 1
        if used > max_factorizations:
            raise BackendError("MODAL_SPARSE_REFERENCE_BUDGET", "Factorization count exceeded")
        order, L, block, block_inverse, negative = _symmetric_blocks(H, max_factor_nnz, cancelled)
        fill = 2 * L.nnz + block.nnz + block_inverse.nnz
        peak_fill = max(peak_fill, fill)
        columns = np.diff(L.indptr).astype(np.int64)
        if 2 * int(columns @ columns) > 1_000_000:
            raise BackendError("MODAL_SPARSE_REFERENCE_BUDGET", "Reconstruction work exceeded")
        difference = _exact_reconstruction_residual(H[order, :][:, order], L, block, cancelled)
        error = (difference + extra_error) / (1 - _gamma(H.shape[0] + 8))
        # |L^-1| <= (I-|L-I|)^-1. Keep the |D| weights inside the bound.
        C = eye(H.shape[0], format="csc") - abs(L - eye(H.shape[0], format="csc"))
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            first = spsolve_triangular(C, np.ones(H.shape[0]), lower=True, unit_diagonal=True)
            rows = spsolve_triangular(
                C.T.tocsr(), abs(block_inverse) @ first, lower=False, unit_diagonal=True
            )
            # Count sparse factor entries as well as rows for the comparison solves.
            operations = 64 * (L.nnz + block_inverse.nnz + H.shape[0])
            inverse_bound = float(np.max(rows)) * (1 + _gamma(operations))
            gap = 1 / inverse_bound - error
        if (
            not np.isfinite([gap, error, inverse_bound]).all()
            or gap <= 0
            or np.any(first <= 0)
            or np.any(rows <= 0)
        ):
            # Resolve comparison overestimation without dropping factor signs.
            # Exact column solves retain cancellations and never store an inverse.
            exact_inverse_bound = exact_factor_inverse_norm(L, block, cancelled)
            inverse_bound = exact_inverse_bound
            gap = float(np.nextafter(1 / inverse_bound, 0.0) - error)
        if not np.isfinite([gap, error, inverse_bound]).all() or gap <= 0:
            raise BackendError(
                "MODAL_SPARSE_REFERENCE_UNRESOLVED", "Inertia uncertainty includes zero"
            )

        def solve(rhs: Array) -> Array:
            first = spsolve_triangular(L, rhs[order], lower=True, unit_diagonal=True)
            last = spsolve_triangular(
                L.T.tocsr(), block_inverse @ first, lower=False, unit_diagonal=True
            )
            answer = np.empty_like(rhs)
            answer[order] = last
            return answer

        return negative, gap, solve

    D = diags(1 / np.sqrt(K.diagonal()))
    A, B = (D @ K @ D).tocsc(), (D @ M @ D).tocsc()
    negative, stiffness_lower, _ = inertia(A, 2 * np.finfo(float).eps * _norm(A))
    if negative or stiffness_lower <= _norm(A) * 1e-12:
        raise BackendError("MODAL_SPARSE_REFERENCE_INSTABILITY", "Stiffness positivity unresolved")
    active, inactive = np.flatnonzero(M.diagonal() > 0), np.flatnonzero(M.diagonal() == 0)
    if (
        not len(active)
        or len(values) > len(active)
        or M[inactive, :].nnz
        or np.any(b[inactive] != 0)
    ):
        raise BackendError("MODAL_SPARSE_REFERENCE_MASS", "Unsupported mass range or mode count")
    scale = 1 / np.sqrt(M.diagonal()[active])
    E = diags(scale)
    H = (E @ M[active, :][:, active] @ E).tocsc()
    negative, mass_lower, mass_factor = inertia(H, 2 * np.finfo(float).eps * _norm(H))
    if negative or mass_lower <= _norm(H) * len(active) * 32 * np.finfo(float).eps:
        raise BackendError("MODAL_SPARSE_REFERENCE_MASS", "Positive mass rank unresolved")
    reciprocal_lower = mass_lower * float(np.min(B.diagonal()[active])) / _norm(A)
    reciprocal_upper = _norm(B) / stiffness_lower
    if (
        not np.isfinite([reciprocal_lower, reciprocal_upper]).all()
        or reciprocal_lower <= reciprocal_upper * n * 32 * np.finfo(float).eps
    ):
        raise BackendError(
            "MODAL_SPARSE_REFERENCE_MASS", "Complete finite frequency range unresolved"
        )
    rhs = b[active] * scale[:, None]
    solution = np.asarray(mass_factor(rhs))
    accessible = np.sum(rhs * solution, axis=0)
    residual = np.linalg.norm(rhs - H @ solution, axis=0)
    residual += _gamma(int(np.max(np.diff(H.tocsr().indptr))) + 2) * np.linalg.norm(
        abs(H) @ abs(solution), axis=0
    )
    error_bound = np.linalg.norm(rhs, axis=0) * residual / mass_lower
    error_bound += _gamma(len(active) + 2) * np.sum(abs(rhs * solution), axis=0)
    if (
        not np.isfinite([accessible, error_bound]).all()
        or np.any(accessible < 0)
        or np.any(np.any(b[active] != 0, axis=0) & (accessible == 0))
        or np.any(error_bound > tolerance * accessible)
    ):
        raise BackendError("MODAL_SPARSE_REFERENCE_MASS", "Accessible mass solve unresolved")
    brackets = []

    def count(shift: float) -> int:
        formed = (A - shift * B).tocsc()
        formation_error = exact_shift_residual(K, M, shift, formed, cancelled, scale=D.diagonal())
        return inertia(formed, formation_error)[0]

    for index, value in enumerate(values):
        low, high = float(value * (1 - tolerance / 4)), float(value * (1 + tolerance / 4))
        before, after = count(low), count(high)
        if before > index or after < index + 1:
            raise BackendError(
                "MODAL_SPARSE_REFERENCE_ORDER", "Reported lowest eigenvalue not bracketed"
            )
        brackets.append((low, high, before, after))
    if len(values) < len(active) and count(float(values[-1] * (1 + 1e-8 + tolerance / 4))) != len(
        values
    ):
        raise BackendError(
            "MODAL_QUALITY_REPEATED_GROUP", "Requested modes truncate a nearby group"
        )
    check_cancel(cancelled)
    return SparseReference(
        len(active), accessible, error_bound, tuple(brackets), used, peak_fill, K.nnz + M.nnz
    )
