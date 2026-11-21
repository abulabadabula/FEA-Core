import json
from time import perf_counter

import numpy as np
import pytest
from scipy.sparse import diags

from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal_reference import modal_reference
from fea_backend.postprocessing.modal_sparse_reference import sparse_modal_reference
from tests.evidence import completion_evidence


def test_coordinate_null_mass_spectrum_and_accessible_mass():
    K = diags([2.0, 4, 8, 16, 32, 64])
    M = diags([4.0, 1, 0, 0, 0, 0])
    b = np.zeros((6, 3))
    b[0, 0], b[1, 1] = 8, 3
    result = sparse_modal_reference(K, M, b, np.array([0.5, 4]))
    assert result.finite_modes == 2
    assert result.accessible_mass == pytest.approx([16, 9, 0])
    assert np.max(result.accessible_error_bound) < 1e-10
    assert result.brackets[0][2:] == (0, 1)
    assert result.brackets[1][2:] == (1, 2)


def test_repeated_group_and_lowest_order_are_independently_verified():
    K, M, b = diags([1.0, 1, 4, 9, 16, 25]), diags(np.ones(6)), np.zeros((6, 3))
    with pytest.raises(BackendError) as error:
        sparse_modal_reference(K, M, b, np.array([1.0]))
    assert error.value.code == "MODAL_QUALITY_REPEATED_GROUP"
    result = sparse_modal_reference(K, M, b, np.array([1.0, 1]))
    assert all(bracket[2:] == (0, 2) for bracket in result.brackets)
    with pytest.raises(BackendError) as error:
        sparse_modal_reference(K, M, b, np.array([4.0]))
    assert error.value.code == "MODAL_SPARSE_REFERENCE_ORDER"


def test_independent_dense_reference_matches_coupled_massless_system():
    rng = np.random.default_rng(1308)
    Q = rng.standard_normal((8, 8))
    K = Q.T @ Q + 4 * np.eye(8)
    M = np.diag([3.0, 2, 1, 0, 0, 0, 0, 0])
    b = M @ rng.standard_normal((8, 3))
    dense = modal_reference(K, M, b)
    result = sparse_modal_reference(K, M, b, dense.eigenvalues[:2])
    assert result.accessible_mass == pytest.approx(dense.accessible_mass, rel=1e-10)


@pytest.mark.parametrize("n", [16, 64, 240])
def test_axial_chain_independent_analytic_brackets(n):
    k = 200e9 * 0.01 * n / 3
    diagonal = np.full(n, 2 * k)
    diagonal[-1] = k
    K = diags([-k * np.ones(n - 1), diagonal, -k * np.ones(n - 1)], [-1, 0, 1])
    M = diags(np.full(n, 1000.0))
    values = 4 * k / 1000 * np.sin((2 * np.arange(1, 4) - 1) * np.pi / (4 * n + 2)) ** 2
    b = np.zeros((n, 3))
    b[:, 0] = 1000
    start = perf_counter()
    result = sparse_modal_reference(K, M, b, values)
    elapsed = perf_counter() - start
    assert result.accessible_mass == pytest.approx([1000 * n, 0, 0])
    assert result.finite_modes == n
    assert [r[2:] for r in result.brackets] == [(0, 1), (1, 2), (2, 3)]
    (completion_evidence("R13") / f"reference-chain-{n}.json").write_text(
        json.dumps(
            dict(
                expected=values.tolist(),
                brackets=result.brackets,
                accessible_mass=result.accessible_mass.tolist(),
                accessible_error_bound=result.accessible_error_bound.tolist(),
                matrix_nnz=result.matrix_nnz,
                max_factor_nnz=result.max_factor_nnz,
                factorizations=result.factorizations,
                elapsed_seconds=elapsed,
                engineering_scale_qualified=False,
            )
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "fault",
    [
        "negative_k",
        "singular_k",
        "dependent_mass",
        "negative_mass",
        "inactive_excitation",
        "wrong_root",
        "range",
        "fill",
        "count",
    ],
)
def test_refusals(fault):
    K, M, b, values, options = (
        np.eye(6),
        np.diag([1.0, 0.25, 0, 0, 0, 0]),
        np.zeros((6, 3)),
        np.array([1.0]),
        {},
    )
    if fault == "negative_k":
        K[:2, :2] = [[1, 2], [2, 1]]
    elif fault == "singular_k":
        K[:2, :2] = [[1, -1], [-1, 1]]
    elif fault == "dependent_mass":
        M[:2, :2] = [[1, 1], [1, 1]]
    elif fault == "negative_mass":
        M[1, 1] = -1
    elif fault == "inactive_excitation":
        b[2, 0] = 1
    elif fault == "wrong_root":
        values[0] = 2
    elif fault == "range":
        M[1, 1] = 1e-25
    elif fault == "fill":
        options["max_factor_nnz"] = 1
    else:
        options["max_factorizations"] = 3
    with pytest.raises(BackendError):
        sparse_modal_reference(K, M, b, values, **options)


def test_cancelled_before_factorization():
    with pytest.raises(BackendError) as error:
        sparse_modal_reference(
            np.eye(6), np.eye(6), np.zeros((6, 3)), np.ones(1), cancelled=lambda: True
        )
    assert error.value.code == "ANALYSIS_CANCELLED"


def test_ambiguous_nearby_boundary_is_not_silently_accepted():
    K = diags([1.0, 1 + 5e-9, 4, 9, 16, 25])
    with pytest.raises(BackendError):
        sparse_modal_reference(K, np.eye(6), np.zeros((6, 3)), np.ones(1))


@pytest.mark.parametrize("seed", range(5))
def test_symmetric_blocks_reconstruct_and_count_indefinite_inertia(seed):
    from fea_backend.postprocessing.modal_sparse_reference import _symmetric_blocks

    rng = np.random.default_rng(seed)
    R = rng.standard_normal((8, 8))
    H = (R + R.T) / 2
    from scipy.sparse import csc_matrix

    order, L, D, inverse, negative = _symmetric_blocks(csc_matrix(H), 200_000, None)
    assert (L @ D @ L.T).toarray() == pytest.approx(H[order][:, order], abs=1e-12)
    assert (D @ inverse).toarray() == pytest.approx(np.eye(8), abs=1e-12)
    assert negative == np.count_nonzero(np.linalg.eigvalsh(H) < 0)


def test_reference_uses_two_by_two_pivots_without_dense_or_solver_oracles(monkeypatch):
    from scipy.sparse import csc_matrix, csr_matrix

    from fea_backend.solvers.native.advanced3d import (
        sparse_admission,
        sparse_mass_range,
        sparse_pairs,
    )

    def forbidden(*args, **kwargs):
        raise AssertionError("Independent reference invoked a forbidden oracle/dense conversion")

    inverse, sizes = np.linalg.inv, []

    def small_inverse(matrix):
        assert matrix.shape in ((1, 1), (2, 2))
        sizes.append(len(matrix))
        return inverse(matrix)

    monkeypatch.setattr(np.linalg, "inv", small_inverse)
    for name in ("eigh", "eigvalsh"):
        monkeypatch.setattr(np.linalg, name, forbidden)
    for cls in (csc_matrix, csr_matrix):
        monkeypatch.setattr(cls, "toarray", forbidden)
    monkeypatch.setattr(sparse_pairs, "reciprocal_pairs", forbidden)
    monkeypatch.setattr(sparse_admission, "admit_coordinate_mass", forbidden)
    monkeypatch.setattr(sparse_mass_range, "factor_accessible_mass", forbidden)
    K = np.diag([1.0, 1, 1, 4, 9, 16])
    K[0, 1] = K[1, 0] = 0.5
    result = sparse_modal_reference(K, np.eye(6), np.zeros((6, 3)), np.array([0.5, 1.0]))
    assert result.finite_modes == 6 and 2 in sizes


def test_nonzero_accessible_mass_underflow_is_refused():
    b = np.zeros((6, 3))
    b[0, 0] = 1e-200
    with pytest.raises(BackendError):
        sparse_modal_reference(np.diag([1.0, 2, 3, 4, 5, 6]), np.eye(6), b, np.ones(1))


def test_cancellation_during_symmetric_pivot_work():
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 5

    with pytest.raises(BackendError) as error:
        sparse_modal_reference(
            np.eye(6), np.eye(6), np.zeros((6, 3)), np.ones(1), cancelled=cancelled
        )
    assert calls == 5 and error.value.code == "ANALYSIS_CANCELLED"


@pytest.mark.parametrize("kind", ["tip", "self", "floor"])
def test_native_reduced_mass_and_frequencies_match_independent_sparse_reference(kind):
    from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
    from fea_backend.solvers.native.advanced3d.common import projection
    from fea_backend.solvers.native.advanced3d.modal import solve_modal
    from fea_backend.solvers.native.connected3d.verification import POLICY, floor_benchmark
    from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled

    model = compiled(floor_benchmark() if kind == "floor" else benchmark_model(), POLICY)
    mass = (
        MassDefinition(element_self_mass=True)
        if kind == "self"
        else MassDefinition(
            nodal=tuple(
                dict(node_id=n, mass_kg=1000)
                for n in (["t0", "t1", "t2"] if kind == "floor" else ["node:j"])
            )
        )
    )
    state = solve_modal(model, mass, ModalSettings(modes=3))
    T = projection(model, 600)
    influence = np.array(
        [[float(e.dof == d) for d in ("UX", "UY", "UZ")] for e in model.dof_map.entries]
    )
    result = sparse_modal_reference(
        T.T @ state.stiffness @ T,
        T.T @ state.mass @ T,
        np.asarray(T.T @ state.mass @ influence),
        np.array([m.eigenvalue_rad2_s2 for m in state.result.modes]),
    )
    assert result.finite_modes == state.result.resolved_finite_modes
    assert result.accessible_mass == pytest.approx(
        [d.accessible_mass_kg for d in state.result.direction_mass], rel=1e-9
    )
