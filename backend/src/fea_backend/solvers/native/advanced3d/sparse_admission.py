"""Conservative experimental admission for coordinate-null sparse mass systems.

Bounds include floating-point allowances, not formal interval arithmetic proofs.
General dependent active mass rows are refused rather than assigned a rank.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.sparse import csc_matrix, diags
from scipy.sparse.linalg import splu

from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel
from fea_backend.solvers.native.advanced3d.sparse_exact_bounds import exact_factor_inverse_norm
from fea_backend.solvers.native.advanced3d.sparse_pairs import SparsePairs, reciprocal_pairs


@dataclass(frozen=True)
class PositiveBound:
    lower: float
    upper: float
    reconstruction_error: float
    factor_nnz: int


@dataclass(frozen=True)
class SparseAdmission:
    finite_modes: int
    massless_dofs: int
    stiffness: PositiveBound
    active_mass: PositiveBound
    reciprocal_lower: float
    reciprocal_upper: float


def admitted_pairs(
    stiffness: Any, mass_factor: Any, modes: int, *, tolerance: float = 1e-9, cancelled: Any = None
) -> tuple[SparseAdmission, SparsePairs]:
    """Research entry point: enforce admission before requesting sparse pairs."""
    admission = admit_coordinate_mass(stiffness, mass_factor, cancelled=cancelled)
    if not 1 <= modes <= admission.finite_modes:
        raise BackendError("MODAL_MODE_COUNT", "Requested modes exceed admitted finite rank")
    F = csc_matrix(mass_factor, dtype=float)
    pairs = reciprocal_pairs(stiffness, F @ F.T, modes, tolerance=tolerance, cancelled=cancelled)
    return admission, pairs


def _positive_bound(matrix: Any, max_factor_nnz: int, cancelled: Any) -> PositiveBound:
    """Bound lambda_min using A approximately L D L.T and inverse norm bounds."""
    check_cancel(cancelled)
    try:
        factor = splu(
            matrix,
            permc_spec="MMD_AT_PLUS_A",
            diag_pivot_thresh=0,
            options={"SymmetricMode": True, "Equil": False},
        )
    except RuntimeError as exc:
        raise BackendError("SPARSE_ADMISSION_UNRESOLVED", "Sparse positive factor failed") from exc
    check_cancel(cancelled)
    L, U = factor.L, factor.U
    fill = L.nnz + U.nnz
    diagonal = U.diagonal()
    if (
        fill > max_factor_nnz
        or not np.array_equal(factor.perm_r, factor.perm_c)
        or not np.isfinite(diagonal).all()
        or np.any(diagonal <= 0)
    ):
        raise BackendError("SPARSE_ADMISSION_UNRESOLVED", "Positive symmetric factor unresolved")
    # Bound multiplication work before forming the sparse symmetric reconstruction.
    lengths = np.diff(L.indptr).astype(np.int64)
    if int(lengths @ lengths) > 1_000_000:
        raise BackendError("SPARSE_ADMISSION_BUDGET", "Factor reconstruction work exceeded")
    product = L @ diags(diagonal) @ L.T
    inverse_permutation = np.argsort(factor.perm_r)
    permuted = matrix[inverse_permutation, :][:, inverse_permutation]
    error = float(abs(permuted - product).sum(axis=1).max())
    upper = float(abs(matrix).sum(axis=1).max())
    magnitude = float((abs(L) @ diags(diagonal) @ abs(L.T)).sum(axis=1).max())
    rounding = len(diagonal) * 32 * np.finfo(float).eps
    error += rounding * (upper + magnitude)

    def inverse_norm_bound(triangular: Any, reverse: bool) -> float:
        C = triangular.tocsr()
        z = np.ones(C.shape[0])
        with np.errstate(over="ignore", invalid="ignore"):
            for row in range(len(z) - 1, -1, -1) if reverse else range(len(z)):
                check_cancel(cancelled)
                start, stop = C.indptr[row : row + 2]
                columns, values = C.indices[start:stop], C.data[start:stop]
                active = columns != row
                z[row] = (1 + abs(values[active]) @ z[columns[active]]) * (1 + rounding)
        return float(np.max(z))

    one = inverse_norm_bound(L.T, True)
    infinity = inverse_norm_bound(L, False)
    with np.errstate(over="ignore", invalid="ignore"):
        lower = float(np.min(diagonal) / (one * infinity) - error)
    if not np.isfinite(lower) or lower <= upper * 1e-12:
        norm = exact_factor_inverse_norm(L, diags(diagonal, format="csc"), cancelled)
        lower = float(np.nextafter(1 / norm, 0.0) - error)
    if not np.isfinite([lower, upper, error]).all() or lower <= upper * 1e-12:
        raise BackendError("SPARSE_ADMISSION_UNRESOLVED", "Positive lower bound unresolved")
    return PositiveBound(lower, upper, error, fill)


def admit_coordinate_mass(
    stiffness: Any,
    mass_factor: Any,
    *,
    max_factor_nnz: int = 200_000,
    cancelled: Any = None,
) -> SparseAdmission:
    """Admit a bounded subset; caller binds supplied physical factor provenance.

    Exact zero mass rows are permitted. A singular nonzero active block is refused.
    No dense rank/eigenvalue computation or fictitious mass is used.
    """
    check_cancel(cancelled)
    if np.iscomplexobj(stiffness) or np.iscomplexobj(mass_factor):
        raise BackendError("SPARSE_ADMISSION_INVALID", "Real stiffness and factor required")
    K, F = (
        csc_matrix(stiffness, dtype=float, copy=True),
        csc_matrix(mass_factor, dtype=float, copy=True),
    )
    for matrix in (K, F):
        matrix.sum_duplicates()
        matrix.eliminate_zeros()
    n = K.shape[0]
    if (
        K.shape != (n, n)
        or F.shape[0] != n
        or not 1 <= n <= 1200
        or not 1 <= F.shape[1] <= 2400
        or K.nnz + F.nnz > 200_000
        or not 1 <= max_factor_nnz <= 200_000
    ):
        raise BackendError("SPARSE_ADMISSION_BUDGET", "Sparse admission budget exceeded")
    if (
        not np.isfinite(K.data).all()
        or not np.isfinite(F.data).all()
        or np.any(K.diagonal() <= 0)
        or F.nnz == 0
    ):
        raise BackendError("SPARSE_ADMISSION_INVALID", "Invalid stiffness or mass factor")
    # Symmetry must be exact here: do not silently symmetrize an unverified input.
    if (K - K.T).nnz:
        raise BackendError("SPARSE_ADMISSION_INVALID", "Symmetric stiffness required")
    lengths = np.diff(F.indptr).astype(np.int64)
    if int(lengths @ lengths) > 1_000_000:
        raise BackendError("SPARSE_ADMISSION_BUDGET", "Mass product work exceeded")
    D = diags(1 / np.sqrt(K.diagonal()))
    A, G = (D @ K @ D).tocsc(), (D @ F).tocsc()
    B = (G @ G.T).tocsc()
    active = np.flatnonzero(np.diff(F.tocsr().indptr))
    diagonal = B.diagonal()[active]
    if not np.isfinite(B.data).all() or np.any(diagonal <= 0):
        raise BackendError("SPARSE_ADMISSION_UNRESOLVED", "Mass scale unresolved")
    check_cancel(cancelled)
    stiffness_bound = _positive_bound(A, max_factor_nnz, cancelled)
    E = diags(1 / np.sqrt(diagonal))
    normalized_mass = (E @ B[active, :][:, active] @ E).tocsc()
    mass_bound = _positive_bound(normalized_mass, max_factor_nnz, cancelled)
    # Nonzero spectrum of K^-1/2 M K^-1/2 has this conservative enclosure.
    lower = mass_bound.lower * float(np.min(diagonal)) / stiffness_bound.upper
    upper = float(abs(B).sum(axis=1).max()) / stiffness_bound.lower
    if not np.isfinite([lower, upper]).all() or lower <= upper * n * 32 * np.finfo(float).eps:
        raise BackendError("MODAL_FREQUENCY_RANGE", "Complete finite frequency range unresolved")
    check_cancel(cancelled)
    return SparseAdmission(len(active), n - len(active), stiffness_bound, mass_bound, lower, upper)
