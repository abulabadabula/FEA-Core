"""Internal reciprocal sparse eigenpairs; not a production modal result producer.

M v = mu K v permits singular positive-semidefinite mass without invented inertia.
SciPy supplies generic sparse linear algebra; FE assembly remains project-owned.
"""

from dataclasses import dataclass
from time import perf_counter
from typing import Any

import numpy as np
from scipy.linalg import eigh
from scipy.sparse import csc_matrix, diags
from scipy.sparse.linalg import ArpackNoConvergence, LinearOperator, eigsh, splu

from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel
from fea_backend.solvers.native.elements import Array


@dataclass(frozen=True)
class SparsePairs:
    eigenvalues: Array
    vectors: Array
    residuals: Array
    reduced_dofs: int
    matrix_nnz: int
    factor_nnz: int
    solves: int
    elapsed_seconds: float
    arpack_inverse_applications: int = 0
    refinement_steps: int = 0
    iteration_limit: int = 1000


def reciprocal_pairs(
    stiffness: Any,
    mass: Any,
    modes: int,
    *,
    tolerance: float = 1e-9,
    maxiter: int = 1000,
    max_dofs: int = 1200,
    max_nnz: int = 200_000,
    max_factor_nnz: int = 1_000_000,
    cancelled: Any = None,
) -> SparsePairs:
    """Bounded research path; no total finite rank or accessible-mass claim."""
    start = perf_counter()
    check_cancel(cancelled)
    if np.iscomplexobj(stiffness) or np.iscomplexobj(mass):
        raise BackendError("SPARSE_MODAL_INVALID", "Real matrices required")
    K, M = csc_matrix(stiffness, dtype=float, copy=True), csc_matrix(mass, dtype=float, copy=True)
    K.sum_duplicates()
    M.sum_duplicates()
    K.eliminate_zeros()
    M.eliminate_zeros()
    n = K.shape[0]
    if (
        K.shape != (n, n)
        or M.shape != K.shape
        or not 4 <= n <= max_dofs <= 1200
        or not 1 <= modes < n - 1
        or maxiter < 1
        or not 1e-12 <= tolerance <= 1e-5
        or K.nnz + M.nnz > max_nnz
        or max_factor_nnz < 1
    ):
        raise BackendError("SPARSE_MODAL_BUDGET", "Invalid dimensions or prototype budget")
    for A in (K, M):
        if not np.isfinite(A.data).all():
            raise BackendError("SPARSE_MODAL_INVALID", "Nonfinite matrix")
        delta = A - A.T
        if delta.nnz and np.max(np.abs(delta.data)) > 1e-12 * max(np.max(np.abs(A.data)), 1e-300):
            raise BackendError("SPARSE_MODAL_INVALID", "Nonsymmetric matrix")
    if np.any(K.diagonal() <= 0) or M.nnz == 0:
        raise BackendError("SPARSE_MODAL_INVALID", "Nonpositive stiffness diagonal or empty mass")
    scale = 1 / np.sqrt(K.diagonal())
    D = diags(scale, format="csc")
    A, B = (D @ K @ D).tocsc(), (D @ M @ D).tocsc()
    seed = np.random.default_rng(1301).standard_normal(n)
    try:
        # Numerical admissibility checks, not a formal sparse SPD/rank certificate.
        if eigsh(A, k=1, which="SA", v0=seed, maxiter=maxiter, tol=tolerance)[0][0] <= 1e-12:
            raise BackendError("SPARSE_MODAL_STABILITY", "Unresolved or nonpositive stiffness")
        smallest = eigsh(B, k=1, which="SA", v0=seed, maxiter=maxiter, tol=tolerance)[0][0]
        if smallest < -1e-12 * max(float(abs(B).sum(axis=1).max()), 1e-300):
            raise BackendError("MASS_NOT_PSD", "Negative mass direction")
        factor = splu(A)
        fill = factor.L.nnz + factor.U.nnz
        if fill > max_factor_nnz:
            raise BackendError("SPARSE_MODAL_FILL_LIMIT", "Sparse factor fill exceeds budget")
        solves = 0

        def inverse(x: Array) -> Array:
            nonlocal solves
            check_cancel(cancelled)
            solves += 1
            return np.asarray(factor.solve(x))

        mu, vectors = eigsh(
            B,
            M=A,
            Minv=LinearOperator(A.shape, matvec=inverse, dtype=float),
            k=modes + 1,
            which="LA",
            v0=seed,
            maxiter=maxiter,
            tol=tolerance,
        )
    except ArpackNoConvergence as exc:
        raise BackendError(
            "SPARSE_MODAL_NOT_CONVERGED",
            "Sparse iteration did not converge; partial pairs discarded",
        ) from exc
    except RuntimeError as exc:
        raise BackendError("SPARSE_MODAL_FACTOR_FAILED", "Sparse factorization failed") from exc
    check_cancel(cancelled)
    arpack_solves = solves
    refinement_steps = 0
    order = np.argsort(mu)[::-1]
    mu, vectors = mu[order], vectors[:, order]
    threshold = max(float(mu[0]), 1e-300) * n * 32 * np.finfo(float).eps
    if mu[modes - 1] <= threshold:
        raise BackendError("MODAL_MODE_COUNT", "Requested finite modes unresolved")
    if mu[modes] > threshold and abs(mu[modes] / mu[modes - 1] - 1) < 1e-8:
        raise BackendError("MODAL_REPEATED_GROUP_TRUNCATED", "Include the entire repeated group")
    values, physical = 1 / mu[:modes], scale[:, None] * vectors[:, :modes]
    norms = np.sqrt(np.sum(physical * (M @ physical), axis=0))
    physical /= norms
    elastic, inertia = K @ physical, (M @ physical) * values
    residuals = np.linalg.norm(elastic - inertia, axis=0) / np.maximum(
        np.maximum(np.linalg.norm(elastic, axis=0), np.linalg.norm(inertia, axis=0)), 1e-300
    )
    orthogonality = max(
        float(np.max(np.abs(physical.T @ M @ physical - np.eye(modes)))),
        float(
            np.max(
                np.abs(
                    (physical.T @ K @ physical) / np.sqrt(np.outer(values, values)) - np.eye(modes)
                )
            )
        ),
    )
    # ARPACK's eigenvalue stopping criterion need not meet the physical
    # residual criterion. Refine only a failed, fully converged finite subspace,
    # once, using the same sparse inverse. Never accept partial ARPACK output.
    if max(float(np.max(residuals)), orthogonality) > tolerance and modes <= 256:
        refinement_steps = 1
        check_cancel(cancelled)
        try:
            trial = np.column_stack(
                [scale * inverse(B @ (physical[:, i] / scale)) / mu[i] for i in range(modes)]
            )
            projected_k = trial.T @ K @ trial
            projected_m = trial.T @ M @ trial
            values, rotation = eigh(
                (projected_k + projected_k.T) / 2,
                (projected_m + projected_m.T) / 2,
            )
        except (np.linalg.LinAlgError, ValueError, RuntimeError) as exc:
            raise BackendError(
                "SPARSE_MODAL_RESIDUAL", "Finite subspace refinement unresolved"
            ) from exc
        physical = trial @ rotation
        check_cancel(cancelled)
        elastic, inertia = K @ physical, (M @ physical) * values
        residuals = np.linalg.norm(elastic - inertia, axis=0) / np.maximum(
            np.maximum(np.linalg.norm(elastic, axis=0), np.linalg.norm(inertia, axis=0)), 1e-300
        )
        orthogonality = max(
            float(np.max(np.abs(physical.T @ M @ physical - np.eye(modes)))),
            float(
                np.max(
                    np.abs(
                        (physical.T @ K @ physical) / np.sqrt(np.outer(values, values))
                        - np.eye(modes)
                    )
                )
            ),
        )
    if (
        not np.isfinite(values).all()
        or np.any(values <= 0)
        or not np.isfinite(physical).all()
        or not np.isfinite(residuals).all()
        or not np.isfinite(orthogonality)
    ):
        raise BackendError("SPARSE_MODAL_RESIDUAL", "Nonfinite or nonpositive refined pairs")
    if max(float(np.max(residuals)), orthogonality) > tolerance:
        raise BackendError(
            "SPARSE_MODAL_RESIDUAL", "Returned pairs failed residual or orthogonality checks"
        )
    return SparsePairs(
        values,
        physical,
        residuals,
        n,
        K.nnz + M.nnz,
        fill,
        solves,
        perf_counter() - start,
        arpack_solves,
        refinement_steps,
        maxiter,
    )
