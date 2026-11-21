import json

import numpy as np
import pytest
from scipy.sparse import diags
from scipy.sparse.linalg import ArpackNoConvergence

from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.sparse_pairs import reciprocal_pairs
from tests.evidence import completion_evidence


def test_singular_mass_keeps_massless_elastic_equilibrium():
    K = np.diag([4.0, 3.0, 10.0, 20.0, 30.0, 40.0])
    K[0, 1] = K[1, 0] = -2
    M = np.diag([5.0, 0.0, 1.0, 0.0, 0.0, 0.0])
    result = reciprocal_pairs(K, M, 1)
    assert result.eigenvalues == pytest.approx([8 / 15], rel=1e-10)
    assert result.vectors[1, 0] / result.vectors[0, 0] == pytest.approx(2 / 3)
    assert np.max(result.residuals) < 1e-9
    assert np.array_equal(M.diagonal(), [5, 0, 1, 0, 0, 0])
    (completion_evidence("R13") / "small-system.json").write_text(
        json.dumps(
            dict(
                expected=8 / 15,
                actual=float(result.eigenvalues[0]),
                nnz=result.matrix_nnz,
                factor_nnz=result.factor_nnz,
                solves=result.solves,
                elapsed_seconds=result.elapsed_seconds,
                residual=float(result.residuals[0]),
                engineering_scale_qualified=False,
            )
        ),
        encoding="utf-8",
    )


def test_repeated_group_uses_subspace_and_cannot_be_cut():
    K, M = diags([1.0, 1.0, 4.0, 9.0, 16.0, 25.0]), diags(np.ones(6))
    with pytest.raises(BackendError, match="entire repeated"):
        reciprocal_pairs(K, M, 1)
    result = reciprocal_pairs(K, M, 2)
    assert result.eigenvalues == pytest.approx([1, 1])
    assert np.linalg.norm(result.vectors[2:, :]) < 1e-9
    assert result.vectors[:2].T @ result.vectors[:2] == pytest.approx(np.eye(2), abs=1e-9)


def test_congruence_preserves_known_generalized_spectrum():
    rng = np.random.default_rng(22)
    R, _ = np.linalg.qr(rng.standard_normal((8, 8)))
    K = R.T @ np.diag([1, 4, 9, 16, 25, 36, 49, 64]) @ R
    M = R.T @ np.diag([2, 3, 1, 1, 0, 0, 0, 0]) @ R
    r = reciprocal_pairs(K, M, 2)
    assert r.eigenvalues == pytest.approx([0.5, 4 / 3], rel=1e-9)


@pytest.mark.parametrize(
    "fault", ["indefinite_k", "negative_m", "nonsymmetric", "nan", "budget", "fill"]
)
def test_admissibility_and_budgets(fault):
    K, M, kwargs = np.diag([1.0, 2.0, 3.0, 4.0, 5.0, 6.0]), np.eye(6), {}
    if fault == "indefinite_k":
        K[0, 1] = K[1, 0] = 10
    elif fault == "negative_m":
        M[0, 0] = -1
    elif fault == "nonsymmetric":
        K[0, 1] = 1
    elif fault == "nan":
        M[0, 0] = np.nan
    elif fault == "budget":
        kwargs["max_nnz"] = 1
    else:
        kwargs["max_factor_nnz"] = 1
    with pytest.raises(BackendError):
        reciprocal_pairs(K, M, 1, **kwargs)


def test_partial_arpack_results_are_discarded(monkeypatch):
    def fail(*args, **kwargs):
        raise ArpackNoConvergence("test", np.array([1.0]), np.ones((6, 1)))

    monkeypatch.setattr("fea_backend.solvers.native.advanced3d.sparse_pairs.eigsh", fail)
    with pytest.raises(BackendError) as error:
        reciprocal_pairs(np.eye(6), np.eye(6), 1)
    assert error.value.code == "SPARSE_MODAL_NOT_CONVERGED"


def test_cancelled_request_does_not_factor():
    with pytest.raises(BackendError) as error:
        reciprocal_pairs(np.eye(6), np.eye(6), 1, cancelled=lambda: True)
    assert error.value.code == "ANALYSIS_CANCELLED"
