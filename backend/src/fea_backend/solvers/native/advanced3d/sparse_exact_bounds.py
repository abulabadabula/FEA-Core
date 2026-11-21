"""Exact sparse congruence/shift defects and inverse norms without a stored inverse."""

from fractions import Fraction
from typing import Any

import numpy as np

from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel


def exact_shift_residual(
    stiffness: Any,
    mass: Any,
    shift: float,
    formed: Any,
    cancelled: Any = None,
    *,
    max_work: int = 1_000_000,
    scale: Any = None,
) -> float:
    """Upward norm of exact S*(K - shift*M)*S - floating formed matrix.

    S is the positive stored diagonal scale (identity by default). This includes
    normalization/shift formation rounding, but does not certify FE assembly.
    """
    check_cancel(cancelled)
    matrices = [matrix.tocsr() for matrix in (stiffness, mass, formed)]
    n = matrices[0].shape[0]
    if (
        not 1 <= n <= 1200
        or any(matrix.shape != (n, n) for matrix in matrices)
        or not 1 <= max_work <= 1_000_000
        or 6 * sum(matrix.nnz for matrix in matrices) + 3 * n > max_work
    ):
        raise BackendError("MODAL_SPARSE_REFERENCE_BUDGET", "Exact shift work exceeded")
    if (
        not np.isfinite(shift)
        or any(not matrix.has_canonical_format for matrix in matrices)
        or any(not np.isfinite(matrix.data).all() for matrix in matrices)
    ):
        raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Invalid stored shift inputs")
    scaling = np.ones(n) if scale is None else np.asarray(scale)
    if (
        scaling.shape != (n,)
        or np.iscomplexobj(scaling)
        or not np.isfinite(scaling).all()
        or np.any(scaling <= 0)
    ):
        raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Positive diagonal scale required")
    exact_scale = [Fraction(float(value)) for value in scaling]
    exact = Fraction()
    weights = (Fraction(1), -Fraction(float(shift)), Fraction(-1))
    for i in range(n):
        check_cancel(cancelled)
        row: dict[int, Fraction] = {}
        for index, (matrix, weight) in enumerate(zip(matrices, weights, strict=True)):
            for offset in range(matrix.indptr[i], matrix.indptr[i + 1]):
                j = int(matrix.indices[offset])
                value = weight * Fraction(float(matrix.data[offset]))
                if index < 2:
                    value *= exact_scale[i] * exact_scale[j]
                row[j] = row.get(j, Fraction()) + value
        exact = max(exact, sum((abs(value) for value in row.values()), Fraction()))
    try:
        result = float(exact)
    except OverflowError as exc:
        raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Shift residual overflow") from exc
    if np.isfinite(result) and Fraction(result) < exact:
        result = float(np.nextafter(result, np.inf))
    if not np.isfinite(result) or Fraction(result) < exact:
        raise BackendError(
            "MODAL_SPARSE_REFERENCE_UNRESOLVED", "Shift residual rounding unresolved"
        )
    return result


def exact_factor_inverse_norm(
    lower: Any,
    diagonal: Any,
    cancelled: Any = None,
    *,
    max_work: int = 1_000_000,
    max_bits: int = 16_384,
) -> float:
    """Upward bound on ||(L D L.T)^-1||_infinity for stored binary factors.

    Unit triangular L and symmetric nonsingular 1/2-block D are required.
    Exact rational solves retain cancellations; only one vector/column is stored.
    Work and integer-size guards are estimates, not a hard allocator/time limit.
    """
    check_cancel(cancelled)
    L, D = lower.tocsr(copy=True), diagonal.tocsr(copy=True)
    for matrix in (L, D):
        matrix.sum_duplicates()
        matrix.eliminate_zeros()
    n = L.shape[0]
    if (
        L.shape != (n, n)
        or D.shape != L.shape
        or not 1 <= n <= 1200
        or not 1 <= max_work <= 1_000_000
        or not 1 <= max_bits <= 16_384
        or L.nnz + D.nnz > 200_000
        or n * (4 * L.nnz + 8 * D.nnz + 4 * n) > max_work
    ):
        raise BackendError("MODAL_SPARSE_REFERENCE_BUDGET", "Exact inverse work exceeded")
    if not np.isfinite(L.data).all() or not np.isfinite(D.data).all():
        raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Nonfinite inverse factors")
    work = 0

    def checked(value: Fraction) -> Fraction:
        nonlocal work
        work += 1
        if (
            work > max_work
            or value.numerator.bit_length() > max_bits
            or value.denominator.bit_length() > max_bits
        ):
            raise BackendError("MODAL_SPARSE_REFERENCE_BUDGET", "Exact inverse arithmetic exceeded")
        return value

    zero, one = Fraction(), Fraction(1)
    rows: list[list[tuple[int, Fraction]]] = [[] for _ in range(n)]
    columns: list[list[tuple[int, Fraction]]] = [[] for _ in range(n)]
    for i in range(n):
        check_cancel(cancelled)
        if L[i, i] != 1:
            raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Unit lower factor required")
        for offset in range(L.indptr[i], L.indptr[i + 1]):
            j, scalar = int(L.indices[offset]), Fraction(float(L.data[offset]))
            if j > i:
                raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Lower factor required")
            if j < i:
                rows[i].append((j, checked(scalar)))
                columns[j].append((i, scalar))
    blocks: list[tuple[int, Fraction, Fraction, Fraction]] = []
    i = 0
    while i < n:
        check_cancel(cancelled)
        width = 2 if i + 1 < n and (D[i, i + 1] != 0 or D[i + 1, i] != 0) else 1
        for row in range(i, i + width):
            if any(j < i or j >= i + width for j in D.indices[D.indptr[row] : D.indptr[row + 1]]):
                raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Block diagonal required")
        a = checked(Fraction(float(D[i, i])))
        if width == 1:
            if not a:
                raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Singular inverse block")
            blocks.append((i, checked(one / a), zero, zero))
        else:
            if D[i, i + 1] != D[i + 1, i]:
                raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Symmetric block required")
            b = checked(Fraction(float(D[i, i + 1])))
            c = checked(Fraction(float(D[i + 1, i + 1])))
            det = checked(checked(a * c) - checked(b * b))
            if not det:
                raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Singular inverse block")
            blocks.append((i, checked(c / det), checked(-b / det), checked(a / det)))
        i += width
    bound = zero
    for column in range(n):
        check_cancel(cancelled)
        vector = [zero] * n
        vector[column] = one
        for i, entries in enumerate(rows):
            check_cancel(cancelled)
            for j, scalar in entries:
                vector[i] = checked(vector[i] - checked(scalar * vector[j]))
        for i, a, b, c in blocks:
            check_cancel(cancelled)
            if b:
                left, right = vector[i], vector[i + 1]
                vector[i] = checked(checked(a * left) + checked(b * right))
                vector[i + 1] = checked(checked(b * left) + checked(c * right))
            else:
                vector[i] = checked(a * vector[i])
        for i in range(n - 1, -1, -1):
            check_cancel(cancelled)
            for j, scalar in columns[i]:
                vector[i] = checked(vector[i] - checked(scalar * vector[j]))
        total = zero
        for value in vector:
            total = checked(total + abs(value))
        bound = max(bound, total)
    # Symmetry makes the maximum exact column sum the infinity norm too.
    try:
        result = float(bound)
    except OverflowError as exc:
        raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Inverse norm overflow") from exc
    if np.isfinite(result) and Fraction(result) < bound:
        result = float(np.nextafter(result, np.inf))
    if not np.isfinite(result) or result <= 0 or Fraction(result) < bound:
        raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "Inverse norm rounding unresolved")
    return result
