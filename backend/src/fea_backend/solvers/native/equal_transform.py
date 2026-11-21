"""Sparse affine congruence and uniquely recoverable forest equation actions."""

from typing import Any

import numpy as np
from scipy.sparse import csr_matrix

from fea_backend.domain.equal import EqualReduction
from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array


def transformation(reduction: EqualReduction) -> Any:
    rows = [i for i, c in enumerate(reduction.column_map) if c is not None]
    columns = [reduction.column_map[i] for i in rows]
    return csr_matrix(
        (np.ones(len(rows), dtype=np.float64), (rows, columns)),
        shape=(len(reduction.column_map), len(reduction.representatives)),
    )


def transform_square(matrix: Any, reduction: EqualReduction) -> Any:
    """T.T @ A @ T for stiffness or a future independently assembled mass matrix.

    This performs only congruence, not mass assembly or dynamic analysis. A static
    u0 does not change the mass matrix. Input/output remain sparse float64.
    """
    matrix = csr_matrix(matrix, dtype=np.float64)
    n = len(reduction.column_map)
    if matrix.shape != (n, n) or not np.isfinite(matrix.data).all():
        raise BackendError(
            "MPC_MATRIX_INVALID", "Congruence requires a finite original square matrix"
        )
    t = transformation(reduction)
    result = (t.T @ matrix @ t).tocsr()
    result.sum_duplicates()
    result.eliminate_zeros()
    if not np.isfinite(result.data).all():
        raise BackendError("NONFINITE_RESULT", "Nonfinite affine congruence")
    return result


def recover_actions(
    reduction: EqualReduction, residual: Array, physical_fixed: tuple[int, ...]
) -> tuple[Array, Array, Array]:
    """r=K*u-f=C.T*lambda+support, rooted at the sole support or a free representative."""
    n, m = residual.shape
    edges: list[list[tuple[int, int, float]]] = [[] for _ in range(n)]
    for j, e in enumerate(reduction.equations):
        edges[e.primary_index].append((e.secondary_index, j, 1.0))
        edges[e.secondary_index].append((e.primary_index, j, -1.0))
    fixed = set(physical_fixed)
    visited = set()
    multipliers = np.zeros((len(reduction.equations), m))
    forces = np.zeros_like(residual)
    for start in (*physical_fixed, *range(n)):
        if start in visited:
            continue
        # All compiled equation groups contain at most one physical support.
        order = []
        stack = [(start, -1, -1, 0.0)]
        while stack:
            node, parent, edge, sign = stack.pop()
            if node in visited:
                continue
            visited.add(node)
            order.append((node, parent, edge, sign))
            stack.extend((child, node, j, s) for child, j, s in edges[node] if child != parent)
        subtotal = {node: residual[node].copy() for node, _, _, _ in order}
        for node, parent, edge, sign in reversed(order):
            if parent >= 0:
                multipliers[edge] = subtotal[node] / sign
                subtotal[parent] += subtotal[node]
    for j, e in enumerate(reduction.equations):
        forces[e.secondary_index] += multipliers[j]
        forces[e.primary_index] -= multipliers[j]
    supports = np.zeros_like(residual)
    for i in fixed:
        supports[i] = residual[i] - forces[i]
    return forces, supports, multipliers
