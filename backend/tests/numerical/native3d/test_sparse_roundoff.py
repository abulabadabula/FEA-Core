"""Independent rowwise rational oracle for sparse stored-factor residual bounds."""

from fractions import Fraction

import numpy as np
import pytest
from scipy.sparse import csc_matrix

from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal_sparse_reference import _exact_reconstruction_residual


@pytest.mark.parametrize("kind", ["mixed", "cancel", "underflow", "scale"])
def test_exact_residual_bounds_independent_dense_rational_triple_product(kind):
    rng = np.random.default_rng(710)
    n = 5
    L = np.tril(rng.normal(size=(n, n)))
    D = np.diag(rng.normal(size=n))
    D[:2, :2] = [[0, 2], [2, 0]]
    H = rng.normal(size=(n, n))
    if kind == "cancel":
        L[2, :2] = [1e16, -1e16]
    elif kind == "underflow":
        L *= 1e-160
        D *= 1e-165
        H[:] = 0
    elif kind == "scale":
        L *= 1e100
        D *= 1e-100
    bound = _exact_reconstruction_residual(csc_matrix(H), csc_matrix(L), csc_matrix(D), None)
    exact = Fraction()
    for i in range(n):
        row = Fraction()
        for j in range(n):
            value = sum(
                (
                    Fraction(float(L[i, a])) * Fraction(float(D[a, b])) * Fraction(float(L[j, b]))
                    for a in range(n)
                    for b in range(n)
                ),
                Fraction(),
            )
            row += abs(Fraction(float(H[i, j])) - value)
        exact = max(exact, row)
    assert Fraction(bound) >= exact
    if bound:
        assert Fraction(float(np.nextafter(bound, 0.0))) < exact


def test_exact_zero_and_cancellation_polling():
    identity = csc_matrix(np.eye(4))
    assert _exact_reconstruction_residual(identity, identity, identity, None) == 0
    with pytest.raises(BackendError) as exc:
        _exact_reconstruction_residual(identity, identity, identity, lambda: True)
    assert exc.value.code == "ANALYSIS_CANCELLED"


def test_exact_work_budget_refuses_before_large_accumulation():
    L = csc_matrix(np.tril(np.ones((100, 100))))
    with pytest.raises(BackendError) as exc:
        _exact_reconstruction_residual(csc_matrix(np.eye(100)), L, csc_matrix(np.eye(100)), None)
    assert exc.value.code == "MODAL_SPARSE_REFERENCE_BUDGET"


def test_unresolved_shift_still_refuses_with_exact_residual():
    from fea_backend.postprocessing.modal_sparse_reference import sparse_modal_reference

    with pytest.raises(BackendError) as exc:
        sparse_modal_reference(
            np.diag([1.0, 2, 3, 4, 5, 6]), np.eye(6), np.zeros((6, 3)), np.array([1 / (1 - 2.5e-9)])
        )
    assert exc.value.code == "MODAL_SPARSE_REFERENCE_UNRESOLVED"
