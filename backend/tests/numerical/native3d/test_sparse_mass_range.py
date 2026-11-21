import json

import numpy as np
import pytest
from scipy.linalg import eigh, solve_triangular
from scipy.sparse import csc_matrix, diags

from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.sparse_mass_range import factor_accessible_mass
from tests.evidence import completion_evidence


def test_constrained_mass_has_analytic_accessible_value():
    # u0=q, u1=2q; u2 is supported. Physical masses are 2,3,7.
    F = csc_matrix([[np.sqrt(2), 2 * np.sqrt(3), 0], [0, 0, 0]])
    b = np.array([[8.0, 0], [0, 0]])
    result = factor_accessible_mass(F, b)
    assert result.accessible_mass == pytest.approx([64 / 14, 0])
    assert result.accessible_mass[0] < 12  # represented mass includes support
    assert max(result.residuals) < 1e-9
    (completion_evidence("R13") / "accessible-mass.json").write_text(
        json.dumps(
            dict(
                expected=64 / 14,
                actual=float(result.accessible_mass[0]),
                residuals=result.residuals.tolist(),
                iterations=result.iterations,
                factor_nnz=result.factor_nnz,
                engineering_scale_qualified=False,
            )
        ),
        encoding="utf-8",
    )


def test_range_mass_matches_complete_dense_basis_under_mpc():
    rng = np.random.default_rng(1302)
    physical_factor = rng.standard_normal((10, 4))
    T = rng.standard_normal((10, 6))
    F = T.T @ physical_factor
    influence = rng.standard_normal((10, 3))
    b = T.T @ physical_factor @ physical_factor.T @ influence
    Q = rng.standard_normal((6, 6))
    K = Q.T @ Q + np.eye(6)
    L = np.linalg.cholesky(K)
    left = solve_triangular(L, F @ F.T, lower=True)
    C = solve_triangular(L, left.T, lower=True).T
    mu, vectors = eigh(C)
    active = mu > mu[-1] * 6 * 32 * np.finfo(float).eps
    modes = solve_triangular(L.T, vectors[:, active], lower=False)
    expected = np.sum((modes.T @ b) ** 2 / mu[active, None], axis=0)
    result = factor_accessible_mass(csc_matrix(F), b)
    assert result.accessible_mass == pytest.approx(expected, rel=1e-9)
    # Keeping one mode cannot define the total accessible denominator.
    captured = (modes[:, -1] @ b) ** 2 / mu[active][-1]
    assert np.all(captured < result.accessible_mass)


def test_redundant_factor_columns_preserve_minimum_norm_mass():
    F = np.array([[1.0, 1.0, 0], [0, 0, 0]])
    result = factor_accessible_mass(F, np.array([[2.0], [0.0]]))
    assert result.accessible_mass == pytest.approx([2.0])


@pytest.mark.parametrize("scale", [1e-80, 1e80])
def test_uniform_mass_units_do_not_change_normalized_problem(scale):
    result = factor_accessible_mass(diags([scale, 2 * scale]), np.array([[scale], [scale]]))
    assert result.accessible_mass == pytest.approx([1.25])


def test_excitation_outside_factor_range_is_refused():
    with pytest.raises(BackendError) as error:
        factor_accessible_mass(diags([1.0, 0]), np.ones((2, 1)))
    assert error.value.code == "SPARSE_MASS_RANGE_UNRESOLVED"


def test_iteration_limit_discards_result():
    with pytest.raises(BackendError) as error:
        factor_accessible_mass(diags(np.arange(1.0, 21)), np.ones((20, 1)), maxiter=1)
    assert error.value.code == "SPARSE_MASS_RANGE_UNRESOLVED"


def test_cancellation_inside_iteration():
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 4

    with pytest.raises(BackendError) as error:
        factor_accessible_mass(diags(np.arange(1.0, 21)), np.ones((20, 1)), cancelled=cancelled)
    assert calls == 4
    assert error.value.code == "ANALYSIS_CANCELLED"


@pytest.mark.parametrize("fault", ["nan", "complex", "shape", "columns", "nnz"])
def test_invalid_inputs_and_budgets(fault):
    F, b, kwargs = np.eye(4), np.ones((4, 1)), {}
    if fault == "nan":
        F[0, 0] = np.nan
    elif fault == "complex":
        F = F.astype(complex) * 1j
    elif fault == "shape":
        b = np.ones((3, 1))
    elif fault == "columns":
        b = np.ones((4, 4))
    else:
        kwargs["max_nnz"] = 1
    with pytest.raises(BackendError):
        factor_accessible_mass(F, b, **kwargs)


def test_zero_factor_and_zero_excitation_are_zero_not_fictitious_mass():
    result = factor_accessible_mass(np.zeros((4, 3)), np.zeros((4, 3)))
    assert np.array_equal(result.accessible_mass, np.zeros(3))
    assert result.iterations == (0, 0, 0)


@pytest.mark.parametrize("amplitude", [1e-200, 1e200])
def test_unresolved_excitation_norm_cannot_be_reported_as_zero(amplitude):
    with pytest.raises(BackendError) as error:
        factor_accessible_mass(np.eye(2), np.full((2, 1), amplitude))
    assert error.value.code == "SPARSE_MASS_INVALID"


def test_positive_mass_underflow_cannot_be_reported_as_zero():
    with pytest.raises(BackendError) as error:
        factor_accessible_mass(np.eye(2) * 1e150, np.ones((2, 1)) * 1e-150)
    assert error.value.code == "SPARSE_MASS_RANGE_UNRESOLVED"


def test_native_tip_mass_factor_matches_production_dense_mass_summary():
    from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
    from fea_backend.solvers.native.advanced3d.common import projection
    from fea_backend.solvers.native.advanced3d.mass import assemble_mass
    from fea_backend.solvers.native.advanced3d.modal import solve_modal
    from fea_backend.solvers.native.connected3d.verification import POLICY
    from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled

    model = compiled(benchmark_model(), POLICY)
    definition = MassDefinition(
        nodal=({"node_id": "node:i", "mass_kg": 400}, {"node_id": "node:j", "mass_kg": 1000})
    )
    M = assemble_mass(model, definition).matrix
    # This fixture has only explicit isotropic nodal lumps: no inferred general factor.
    F = diags(np.sqrt(M.diagonal()))
    assert (F @ F.T - M).nnz == 0 or np.max(abs((F @ F.T - M).data)) < 1e-10
    T = projection(model, 600)
    influence = np.array(
        [[float(e.dof == d) for d in ("UX", "UY", "UZ")] for e in model.dof_map.entries]
    )
    result = factor_accessible_mass(T.T @ F, np.asarray(T.T @ M @ influence))
    dense = solve_modal(model, definition, ModalSettings(modes=3)).result
    assert result.accessible_mass == pytest.approx([1000, 1000, 1000])
    assert result.accessible_mass == pytest.approx(
        [d.accessible_mass_kg for d in dense.direction_mass], rel=1e-9
    )
    assert [d.represented_mass_kg for d in dense.direction_mass] == pytest.approx([1400] * 3)
