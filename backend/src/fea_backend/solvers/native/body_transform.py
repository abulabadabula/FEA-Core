"""Sparse Body congruence and original force/moment recovery, including spatial arms."""

from typing import Any

import numpy as np
from scipy.sparse import csr_matrix

from fea_backend.domain.body import BodyReduction
from fea_backend.errors import BackendError
from fea_backend.preprocessing.body import rigid_rows
from fea_backend.solvers.native.elements import Array


def transformation(reduction: BodyReduction) -> Any:
    ri, ci, values = [], [], []
    for i, row in enumerate(reduction.rows):
        for t in row:
            ri.append(i)
            ci.append(t.column)
            values.append(t.coefficient)
    return csr_matrix(
        (values, (ri, ci)),
        shape=(len(reduction.rows), len(reduction.representatives)),
        dtype=np.float64,
    )


def transform_square(matrix: Any, reduction: BodyReduction) -> Any:
    value = csr_matrix(matrix, dtype=np.float64)
    n = len(reduction.rows)
    if value.shape != (n, n) or not np.isfinite(value.data).all():
        raise BackendError(
            "MPC_MATRIX_INVALID", "Congruence requires a finite original square matrix"
        )
    t = transformation(reduction)
    with np.errstate(over="raise", invalid="raise"):
        try:
            result = (t.T @ value @ t).tocsr()
        except FloatingPointError:
            raise BackendError("NONFINITE_RESULT", "Nonfinite Body congruence") from None
    result.sum_duplicates()
    result.eliminate_zeros()
    if not np.isfinite(result.data).all():
        raise BackendError("NONFINITE_RESULT", "Nonfinite Body congruence")
    return result


def recover_actions(
    reduction: BodyReduction, residual: Array, physical_fixed: tuple[int, ...]
) -> tuple[Array, Array, Array]:
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            answer = _recover_actions(reduction, residual, physical_fixed)
        if any(not np.isfinite(v).all() for v in answer):
            raise BackendError("NONFINITE_RESULT", "Nonfinite Body action recovery")
        return answer
    except (FloatingPointError, OverflowError, np.linalg.LinAlgError):
        raise BackendError("NONFINITE_RESULT", "Unsafe Body action recovery") from None


def _recover_actions(
    reduction: BodyReduction, residual: Array, physical_fixed: tuple[int, ...]
) -> tuple[Array, Array, Array]:
    if (
        residual.ndim != 2
        or residual.shape[0] != len(reduction.rows)
        or not 1 <= residual.shape[1] <= 32
        or not np.isfinite(residual).all()
    ):
        raise BackendError(
            "MPC_VECTOR_INVALID", "Body residual must be finite original-DOF case columns"
        )
    fixed = set(physical_fixed)
    if len(fixed) != len(physical_fixed) or any(not 0 <= i < len(reduction.rows) for i in fixed):
        raise BackendError("MPC_VECTOR_INVALID", "Invalid or repeated physical support index")
    for group in reduction.groups:
        original = {i for node in group.nodes for i in node.indices}
        if fixed & original != set(group.support_indices):
            raise BackendError(
                "MPC_VECTOR_INVALID", "Physical supports differ from frozen Body mapping"
            )
    supports = np.zeros_like(residual)
    included: set[int] = set()
    for group in reduction.groups:
        basis = {
            i: np.asarray(row, dtype=np.float64)
            for node in group.nodes
            for i, row in zip(
                node.indices,
                rigid_rows(node.delta_xyz, reduction.dimension, group.length_scale),
                strict=True,
            )
        }
        ordered = sorted(basis)
        included.update(ordered)
        b = np.stack([basis[i] for i in ordered])
        generalized = b.T @ residual[ordered]
        if group.support_indices:
            a = np.stack([basis[i] for i in group.support_indices])
            scales = 1 / np.linalg.norm(a, axis=1)
            a *= scales[:, None]
            action = np.linalg.lstsq(a.T, generalized, rcond=1e-12)[0]
            for j, i in enumerate(group.support_indices):
                supports[i] = scales[j] * action[j]
    for i in physical_fixed:
        if not 0 <= i < len(reduction.rows):
            raise BackendError("MPC_VECTOR_INVALID", "Invalid physical support index")
        if i not in included:
            supports[i] = residual[i]
    multipliers = np.stack(
        [residual[e.slave_index] - supports[e.slave_index] for e in reduction.equations]
    )
    forces = np.zeros_like(residual)
    for j, e in enumerate(reduction.equations):
        forces[e.slave_index] += multipliers[j]
        for term in e.reference_terms:
            forces[term.index] -= term.coefficient * multipliers[j]
    return forces, supports, multipliers
