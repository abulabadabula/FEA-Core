"""Independent rational elimination checks exact sparse norm/formation bounds."""

from fractions import Fraction

import numpy as np
import pytest
from scipy.sparse import csc_matrix, csr_matrix

from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal_sparse_inverse_bound import (
    exact_factor_inverse_norm,
    exact_shift_residual,
)


def rational_inverse_norm(L, D):
    # Build full rational LDLt, then Gauss-Jordan elimination, independently of
    # production's columnwise factor substitutions (small test oracle only).
    n = len(L)
    A = [
        [
            sum(
                (
                    Fraction(float(L[i, a])) * Fraction(float(D[a, b])) * Fraction(float(L[j, b]))
                    for a in range(n)
                    for b in range(n)
                ),
                Fraction(),
            )
            for j in range(n)
        ]
        for i in range(n)
    ]
    rows = [row + [Fraction(i == j) for j in range(n)] for i, row in enumerate(A)]
    for j in range(n):
        pivot = next(i for i in range(j, n) if rows[i][j])
        rows[j], rows[pivot] = rows[pivot], rows[j]
        scalar = rows[j][j]
        rows[j] = [value / scalar for value in rows[j]]
        for i in range(n):
            if i != j:
                scalar = rows[i][j]
                rows[i] = [
                    left - scalar * right for left, right in zip(rows[i], rows[j], strict=True)
                ]
    return max(sum((abs(value) for value in row[n:]), Fraction()) for row in rows)


@pytest.mark.parametrize("kind", ["positive", "indefinite", "block", "large", "small"])
def test_exact_inverse_norm_matches_independent_elimination(kind, monkeypatch):
    L = np.array([[1.0, 0, 0], [32, 1, 0], [512, 16, 1]])
    D = np.diag([2.0, 3, 4])
    if kind == "indefinite":
        D[1, 1] = -3
    elif kind == "block":
        D[:2, :2] = [[0, 2], [2, 0]]
    elif kind in ("large", "small"):
        L = np.eye(1)
        D = np.array([[1e300 if kind == "large" else 1e-300]])
    expected = rational_inverse_norm(L, D)
    sparse_L, sparse_D = csc_matrix(L), csc_matrix(D)

    def forbidden(*args, **kwargs):
        raise AssertionError("Exact bound used dense conversion or numerical inverse/eigen oracle")

    for cls in (csc_matrix, csr_matrix):
        monkeypatch.setattr(cls, "toarray", forbidden)
    for name in ("inv", "eigh", "eigvalsh"):
        monkeypatch.setattr(np.linalg, name, forbidden)
    result = exact_factor_inverse_norm(sparse_L, sparse_D)
    assert Fraction(result) >= expected
    assert Fraction(float(np.nextafter(result, 0))) < expected


@pytest.mark.parametrize("kind", ["mixed", "cancellation", "underflow", "disjoint", "zero"])
def test_exact_shift_residual_matches_entrywise_oracle(kind):
    A = np.array([[0.1, 0.3], [0.3, 0.2]])
    B, shift = np.array([[0.7, 0], [0, 0.9]]), 1.1
    if kind == "cancellation":
        A, B, shift = np.eye(2) * 1e16, np.eye(2) * (1e16 - 2), 1.0 + 2e-16
    elif kind == "underflow":
        A, B, shift = np.zeros((2, 2)), np.eye(2) * 1e-200, 1e-200
    elif kind == "disjoint":
        B = np.array([[0, 0], [0, 0.9]])
    elif kind == "zero":
        A, B, shift = np.eye(2), np.eye(2), 1.0
    H = (csc_matrix(A) - shift * csc_matrix(B)).tocsc()
    stored = H.toarray()
    expected = max(
        sum(
            (
                abs(
                    Fraction(float(A[i, j]))
                    - Fraction(shift) * Fraction(float(B[i, j]))
                    - Fraction(float(stored[i, j]))
                )
                for j in range(2)
            ),
            Fraction(),
        )
        for i in range(2)
    )
    result = exact_shift_residual(csc_matrix(A), csc_matrix(B), shift, H)
    assert Fraction(result) >= expected
    if result:
        assert Fraction(float(np.nextafter(result, 0))) < expected


def test_exact_arithmetic_budgets_and_cancellation():
    identity = csc_matrix(np.eye(3))
    for operation in (
        lambda cancel: exact_factor_inverse_norm(identity, identity, cancel, max_work=1),
        lambda cancel: exact_shift_residual(identity, identity, 1.0, identity, cancel, max_work=1),
    ):
        with pytest.raises(BackendError) as exc:
            operation(None)
        assert exc.value.code == "MODAL_SPARSE_REFERENCE_BUDGET"
        with pytest.raises(BackendError) as exc:
            operation(lambda: True)
        assert exc.value.code == "ANALYSIS_CANCELLED"
    with pytest.raises(BackendError) as exc:
        exact_factor_inverse_norm(
            csc_matrix([[1.0, 0], [1e100, 1]]), csc_matrix(np.eye(2)), max_bits=32
        )
    assert exc.value.code == "MODAL_SPARSE_REFERENCE_BUDGET"


def test_shift_bound_includes_diagonal_normalization_rounding():
    K, M = np.array([[0.1, 0.3], [0.3, 0.2]]), np.diag([0.7, 0.9])
    scale, shift = np.array([1.7, 0.6]), 1.1
    S = csc_matrix(np.diag(scale))
    formed = (S @ csc_matrix(K) @ S - shift * (S @ csc_matrix(M) @ S)).tocsc()
    stored = formed.toarray()
    expected = max(
        sum(
            (
                abs(
                    Fraction(float(scale[i]))
                    * (Fraction(float(K[i, j])) - Fraction(shift) * Fraction(float(M[i, j])))
                    * Fraction(float(scale[j]))
                    - Fraction(float(stored[i, j]))
                )
                for j in range(2)
            ),
            Fraction(),
        )
        for i in range(2)
    )
    result = exact_shift_residual(csc_matrix(K), csc_matrix(M), shift, formed, scale=scale)
    assert Fraction(result) >= expected > 0
    assert Fraction(float(np.nextafter(result, 0))) < expected


def test_cancellation_during_exact_column_solves():
    polls = 0

    def cancelled():
        nonlocal polls
        polls += 1
        return polls >= 30

    with pytest.raises(BackendError) as exc:
        exact_factor_inverse_norm(
            csc_matrix(np.tril(np.ones((6, 6)))), csc_matrix(np.eye(6)), cancelled
        )
    assert exc.value.code == "ANALYSIS_CANCELLED" and polls == 30


@pytest.mark.parametrize(
    "D",
    [
        np.array([[1.0, 1], [1, 1]]),
        np.array([[1.0, 2], [1, 1]]),
        np.diag([1.0, 0.0]),
        np.diag([1.0, np.nextafter(0.0, 1.0)]),
    ],
)
def test_singular_invalid_or_overflowing_inverse_is_refused(D):
    with pytest.raises(BackendError) as exc:
        exact_factor_inverse_norm(csc_matrix(np.eye(2)), csc_matrix(D))
    assert exc.value.code == "MODAL_SPARSE_REFERENCE_UNRESOLVED"
