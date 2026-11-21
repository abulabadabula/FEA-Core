"""Sparse affine XY congruence and independent physical/constraint action recovery."""

from typing import Any

import numpy as np
from scipy.sparse import csr_matrix

from fea_backend.domain.diaphragm import DiaphragmReduction
from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array


def transformation(reduction: DiaphragmReduction) -> Any:
    rows, columns, values = [], [], []
    for i, terms in enumerate(reduction.rows):
        for term in terms:
            rows.append(i)
            columns.append(term.column)
            values.append(term.coefficient)
    return csr_matrix(
        (values, (rows, columns)),
        shape=(len(reduction.rows), len(reduction.representatives)),
        dtype=np.float64,
    )


def transform_square(matrix: Any, reduction: DiaphragmReduction) -> Any:
    value = csr_matrix(matrix, dtype=np.float64)
    n = len(reduction.rows)
    if value.shape != (n, n) or not np.isfinite(value.data).all():
        raise BackendError(
            "MPC_MATRIX_INVALID", "Congruence requires a finite original square matrix"
        )
    t = transformation(reduction)
    result = (t.T @ value @ t).tocsr()
    result.sum_duplicates()
    result.eliminate_zeros()
    if not np.isfinite(result.data).all():
        raise BackendError("NONFINITE_RESULT", "Nonfinite diaphragm congruence")
    return result


def recover_actions(
    reduction: DiaphragmReduction, residual: Array, physical_fixed: tuple[int, ...]
) -> tuple[Array, Array, Array]:
    supports = np.zeros_like(residual)
    included = set()
    for group in reduction.groups:
        length = group.length_scale
        basis = {group.reference_indices[2]: np.array([0.0, 0.0, 1 / length])}
        for node in group.nodes:
            dx, dy = node.delta_xy
            basis[node.ux_index] = np.array([1.0, 0.0, -dy / length])
            basis[node.uy_index] = np.array([0.0, 1.0, dx / length])
        ordered = sorted(basis)
        included.update(ordered)
        b = np.stack([basis[i] for i in ordered])
        generalized = b.T @ residual[ordered]
        if group.support_indices:
            a = np.stack([basis[i] for i in group.support_indices])
            scales = 1 / np.linalg.norm(a, axis=1)
            a *= scales[:, None]
            action = np.linalg.lstsq(a.T, generalized, rcond=1e-12)[0]
            for j, index in enumerate(group.support_indices):
                supports[index] = scales[j] * action[j]
    for i in physical_fixed:
        if i not in included:
            supports[i] = residual[i]
    multipliers = np.stack(
        [residual[e.slave_index] - supports[e.slave_index] for e in reduction.equations]
    )
    forces = np.zeros_like(residual)
    for j, e in enumerate(reduction.equations):
        forces[e.slave_index] += multipliers[j]
        forces[e.reference_index] -= multipliers[j]
        forces[e.rotation_index] -= e.rotation_coefficient * multipliers[j]
    return forces, supports, multipliers
