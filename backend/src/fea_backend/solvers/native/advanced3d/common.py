"""Frozen dependencies, exact constraint projection and bounded SPD factorization."""

import json
from pathlib import Path
from typing import Any

import numpy as np
from scipy.linalg import cho_factor, cho_solve, eigvalsh
from scipy.sparse import diags
from scipy.sparse.linalg import splu

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import Contract
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array
from fea_backend.solvers.native.modal.matrices import is_planar
from fea_backend.solvers.native.spatial_constraints import matrices

VERSION = "native-advanced3d/1"


def source_hash() -> str:
    root = Path(__file__).resolve().parents[3]
    return digest(
        b"".join(
            p.relative_to(root).as_posix().encode() + b"\0" + p.read_bytes() + b"\0"
            for p in sorted(root.rglob("*.py"))
            if "_migrations" not in p.relative_to(root).parts
        )
    )


def dependency(model: AnalysisModel, *settings: Contract | str) -> str:
    # Include the complete compiled state, not only a caller-supplied hash label.
    return digest(
        json.dumps(
            [
                VERSION,
                model.model_dump(mode="json"),
                *[s.model_dump(mode="json") if isinstance(s, Contract) else s for s in settings],
            ],
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    )


def projection(model: AnalysisModel, budget: int) -> Any:
    if is_planar(model):
        from scipy.sparse import csr_matrix

        if any(
            v is not None
            for v in (
                model.equal_reduction,
                model.body_reduction,
                model.diaphragm_reduction,
                model.spatial_reduction,
            )
        ):
            raise BackendError(
                "MODAL_PLANAR_CONSTRAINT_UNSUPPORTED", "Planar modal MPC is not qualified"
            )
        if any(e.prescribed_value not in (None, 0) for e in model.dof_map.entries):
            raise BackendError("ADVANCED_PRESCRIBED_UNSUPPORTED", "Homogeneous supports required")
        free = model.dof_map.free_indices
        if not 0 < len(free) <= budget:
            raise BackendError(
                "ADVANCED_RESOURCE_LIMIT", "Reduced DOF budget exceeded or no free DOFs"
            )
        return csr_matrix(
            (np.ones(len(free)), (free, range(len(free)))),
            shape=(len(model.dof_map.entries), len(free)),
        )
    if model.spatial_reduction is None:
        raise BackendError("ADVANCED_CONSTRAINT_POLICY", "Explicit spatial_rigid_3d required")
    if any(model.spatial_reduction.offsets):
        raise BackendError("ADVANCED_PRESCRIBED_UNSUPPORTED", "Homogeneous supports required")
    T, _ = matrices(model.spatial_reduction)
    if not 0 < T.shape[1] <= budget:
        raise BackendError("ADVANCED_RESOURCE_LIMIT", "Reduced DOF budget exceeded or no free DOFs")
    return T


def spd(matrix: Array) -> tuple[Array, Any, float]:
    if not np.isfinite(matrix).all() or np.any(np.diag(matrix) <= 0):
        raise BackendError("ADVANCED_INSTABILITY", "Nonpositive stiffness diagonal")
    scale = 1 / np.sqrt(np.diag(matrix))
    normalized = matrix * scale[:, None] * scale[None, :]
    if not np.allclose(normalized, normalized.T, rtol=0, atol=1e-10):
        raise BackendError("ADVANCED_MATRIX_ASYMMETRIC", "Stiffness is not symmetric")
    normalized = (normalized + normalized.T) / 2
    eigenvalues = eigvalsh(normalized)
    if eigenvalues[0] <= eigenvalues[-1] / 1e12:
        raise BackendError(
            "ADVANCED_INSTABILITY", "Mechanism, buckling or ill-conditioned stiffness"
        )
    return scale, cho_factor(normalized, lower=True), float(eigenvalues[-1] / eigenvalues[0])


def solve_spd(matrix: Array, rhs: Array) -> tuple[Array, float]:
    scale, factor, condition = spd(matrix)
    s = scale if rhs.ndim == 1 else scale[:, None]
    return np.asarray(s * cho_solve(factor, s * rhs)), condition


def check_cancel(cancelled: Any) -> None:
    if cancelled is not None and cancelled():
        raise BackendError("ANALYSIS_CANCELLED", "Native analysis cancelled")


def constraint_actions(model: AnalysisModel, residual: Array) -> tuple[Array, Array]:
    """Separate physical supports from MPC actions; never call MPC forces supports."""
    reduction = model.spatial_reduction
    assert reduction is not None
    _, A = matrices(reduction)
    if not reduction.equations:
        return np.zeros_like(residual), np.zeros_like(residual)
    variables = np.array(
        [
            1 / reduction.rotation_length_scale if e.dof.startswith("R") else 1.0
            for e in model.dof_map.entries
        ]
    )
    scaled = A @ diags(variables)
    scale = 1 / np.asarray(abs(scaled).max(axis=1).toarray()).ravel()
    pivot = (diags(scale) @ scaled[:, list(reduction.pivots)]).tocsc()
    multiplier = splu(pivot.T.tocsc()).solve(
        variables[list(reduction.pivots), None] * residual[list(reduction.pivots)]
    )
    multipliers = scale[:, None] * multiplier
    error = np.linalg.norm(A.T @ multipliers - residual) / max(np.linalg.norm(residual), 1.0)
    if error > 1e-7:
        raise BackendError(
            "ADVANCED_CONSTRAINT_RESIDUAL", "Unbalanced generalized constraint action"
        )
    n = reduction.support_count
    return np.asarray(A[:n].T @ multipliers[:n]), np.asarray(A[n:].T @ multipliers[n:])
