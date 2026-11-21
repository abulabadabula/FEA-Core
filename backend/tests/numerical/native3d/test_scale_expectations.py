"""Check the independent scale fixture's closed form against small matrix actions."""

import math

import pytest

from tests.r13_scale_cases import EA, LENGTH, TOTAL_MASS, expected, mass


@pytest.mark.parametrize("count", [4, 7, 16])
def test_discrete_chain_expectations_satisfy_boundary_equations(count):
    for mode in expected(count):
        q = mode["shape"]
        eigenvalue = (mode["frequency_hz"] * 2 * math.pi) ** 2
        for i, value in enumerate(q):
            action = (2 if i < count - 1 else 1) * value
            if i:
                action -= q[i - 1]
            if i < count - 1:
                action -= q[i + 1]
            assert EA * count / LENGTH * action == pytest.approx(
                eigenvalue * TOTAL_MASS / count * value, rel=1e-11, abs=1e-5
            )
    # Division into seven stations need not sum to the exact binary total.
    assert abs(math.fsum(v["mass_kg"] for v in mass(count)["nodal"]) - TOTAL_MASS) <= math.ulp(
        TOTAL_MASS
    )


def test_fixed_mass_chain_continuum_convergence():
    errors = [
        [abs(m["frequency_hz"] / m["continuum_frequency_hz"] - 1) for m in expected(count)]
        for count in [16, 64, 240, 480]
    ]
    for j in range(3):
        assert all(errors[i + 1][j] < errors[i][j] for i in range(3))
        assert errors[-1][j] < 0.0011


def test_480_chain_exact_reconstruction_resolves_analytic_brackets():
    import numpy as np
    from scipy.sparse import diags

    from fea_backend.postprocessing.modal_sparse_reference import sparse_modal_reference

    count = 480
    stiffness, nodal = EA * count / LENGTH, TOTAL_MASS / count
    diagonal = np.full(count, 2 * stiffness)
    diagonal[-1] = stiffness
    K = diags(
        [-np.full(count - 1, stiffness), diagonal, -np.full(count - 1, stiffness)], [-1, 0, 1]
    )
    b = np.zeros((count, 3))
    b[:, 0] = nodal
    eigenvalues = np.array([(2 * math.pi * m["frequency_hz"]) ** 2 for m in expected(count)])
    result = sparse_modal_reference(K, diags(np.full(count, nodal)), b, eigenvalues)
    assert result.finite_modes == count
    assert result.accessible_mass == pytest.approx([TOTAL_MASS, 0, 0], rel=1e-10)
    assert [row[2:] for row in result.brackets] == [(0, 1), (1, 2), (2, 3)]
