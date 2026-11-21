import json

import numpy as np
import pytest
from scipy.linalg import eigvalsh
from scipy.sparse import diags

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import projection
from fea_backend.solvers.native.advanced3d.mass_factor import assemble_mass_factor
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.advanced3d.sparse_admission import (
    admit_coordinate_mass,
    admitted_pairs,
)
from fea_backend.solvers.native.connected3d.verification import POLICY, floor_benchmark
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled
from fea_backend.solvers.native.shell.kernel import assemble
from tests.evidence import completion_evidence


def test_known_singular_mass_rank_and_complete_spectral_enclosure():
    K = diags([2.0, 4, 8, 16, 32, 64])
    F = diags([2.0, 1, 0, 0, 0, 0])
    admitted = admit_coordinate_mass(K, F)
    assert admitted.finite_modes == 2
    assert admitted.massless_dofs == 4
    assert admitted.reciprocal_lower <= 0.25
    assert admitted.reciprocal_upper >= 2
    assert admitted.stiffness.lower > 0
    assert admitted.active_mass.lower > 0


@pytest.mark.parametrize("seed", range(5))
def test_bounds_enclose_independent_dense_spectrum_with_permutation(seed):
    rng = np.random.default_rng(seed)
    # Sparse SPD ring has ordering/fill; reference uses full dense eigenspectra.
    K = np.diag(np.full(12, 4.0))
    for i in range(12):
        K[i, (i + 1) % 12] = K[(i + 1) % 12, i] = -1
    p = rng.permutation(12)
    K = K[p][:, p]
    F = np.diag(np.r_[rng.uniform(0.5, 2, 8), np.zeros(4)])
    result = admit_coordinate_mass(K, F)
    D = np.diag(1 / np.sqrt(K.diagonal()))
    values = eigvalsh(D @ F @ F.T @ D, D @ K @ D)
    finite = values[values > 1e-12]
    assert len(finite) == result.finite_modes == 8
    assert result.reciprocal_lower <= min(finite)
    assert result.reciprocal_upper >= max(finite)
    assert result.stiffness.lower <= min(eigvalsh(D @ K @ D))


@pytest.mark.parametrize("kind", ["tip", "self", "floor"])
def test_real_native_factor_admission_and_sparse_pairs(kind):
    model = compiled(floor_benchmark() if kind == "floor" else benchmark_model(), POLICY)
    definition = (
        MassDefinition(element_self_mass=True)
        if kind == "self"
        else MassDefinition(
            nodal=tuple(
                dict(node_id=node, mass_kg=1000)
                for node in (["t0", "t1", "t2"] if kind == "floor" else ["node:j"])
            )
        )
    )
    mass = assemble_mass_factor(model, definition)
    T = projection(model, 600)
    K, _, _, _, _ = assemble(model, None, False)
    Kr, F = T.T @ K @ T, T.T @ mass.factor
    admitted, sparse = admitted_pairs(Kr, F, 2)
    dense = solve_modal(model, definition, ModalSettings(modes=3)).result
    assert admitted.finite_modes == dense.resolved_finite_modes
    assert sparse.eigenvalues == pytest.approx(
        [m.eigenvalue_rad2_s2 for m in dense.modes[:2]], rel=1e-9
    )
    (completion_evidence("R13") / f"admission-{kind}.json").write_text(
        json.dumps(
            dict(
                finite_modes=admitted.finite_modes,
                massless_dofs=admitted.massless_dofs,
                reciprocal_lower=admitted.reciprocal_lower,
                reciprocal_upper=admitted.reciprocal_upper,
                stiffness_lower=admitted.stiffness.lower,
                mass_lower=admitted.active_mass.lower,
                engineering_scale_qualified=False,
            )
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("fault", ["mechanism", "indefinite", "dependent", "range", "budget"])
def test_unresolved_system_is_refused(fault):
    K, F, kwargs = np.eye(6), np.eye(6), {}
    if fault == "mechanism":
        K[:2, :2] = [[1, -1], [-1, 1]]
    elif fault == "indefinite":
        K[:2, :2] = [[1, 2], [2, 1]]
    elif fault == "dependent":
        F[:2, :2] = [[1, 1], [1, 1]]
    elif fault == "range":
        F[0, 0] = 1e-10
    else:
        kwargs["max_factor_nnz"] = 1
    with pytest.raises(BackendError) as error:
        admit_coordinate_mass(K, F, **kwargs)
    assert error.value.code in ("SPARSE_ADMISSION_UNRESOLVED", "MODAL_FREQUENCY_RANGE")


def test_cancellation_during_bound_recurrence():
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 7

    with pytest.raises(BackendError) as error:
        admit_coordinate_mass(np.eye(6), np.eye(6), cancelled=cancelled)
    assert error.value.code == "ANALYSIS_CANCELLED"
    assert calls == 7


def test_entry_point_refuses_excess_modes_before_iteration():
    with pytest.raises(BackendError) as error:
        admitted_pairs(np.eye(6), diags([1.0, 0, 0, 0, 0, 0]), 2)
    assert error.value.code == "MODAL_MODE_COUNT"


@pytest.mark.parametrize("fault", ["nan", "complex", "nonsymmetric", "shape", "empty"])
def test_invalid_inputs(fault):
    K, F = np.eye(6), np.eye(6)
    if fault == "nan":
        F[0, 0] = np.nan
    elif fault == "complex":
        F = F.astype(complex) * 1j
    elif fault == "nonsymmetric":
        K[0, 1] = 1e-15
    elif fault == "shape":
        F = np.eye(5)
    else:
        F[:] = 0
    with pytest.raises(BackendError):
        admit_coordinate_mass(K, F)
