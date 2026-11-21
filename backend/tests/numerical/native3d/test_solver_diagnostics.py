"""Published diagnostics match observed real kernel calls; no numerical output mocks."""

import pytest

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.domain.modal import ModalInput
from fea_backend.postprocessing.modal_inputs import freeze_modal_inputs
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled
from tests.r13_coupled_cases import document, mass


@pytest.mark.parametrize("repeated", [False, True])
def test_diagnostics_match_actual_factor_and_iteration_calls(monkeypatch, repeated):
    from fea_backend.solvers.native.advanced3d import (
        sparse_admission,
        sparse_mass_range,
        sparse_pairs,
    )

    observed = dict(arpack=0, refinement=0, in_arpack=False, range=[], bounds=[], factor_nnz=0)
    lu, eigsh, lsmr, bound = (
        sparse_pairs.splu,
        sparse_pairs.eigsh,
        sparse_mass_range.lsmr,
        sparse_admission._positive_bound,
    )

    class ObservedFactor:
        def __init__(self, value):
            self.value = value

        def __getattr__(self, name):
            return getattr(self.value, name)

        def solve(self, rhs):
            observed["arpack" if observed["in_arpack"] else "refinement"] += 1
            return self.value.solve(rhs)

    def factor(*args, **kwargs):
        actual = lu(*args, **kwargs)
        observed["factor_nnz"] = actual.L.nnz + actual.U.nnz
        return ObservedFactor(actual)

    def eigen(*args, **kwargs):
        observed["in_arpack"] = kwargs.get("Minv") is not None
        try:
            return eigsh(*args, **kwargs)
        finally:
            observed["in_arpack"] = False

    def range_solve(*args, **kwargs):
        actual = lsmr(*args, **kwargs)
        observed["range"].append((actual[2], actual[6]))
        return actual

    def admission(*args, **kwargs):
        actual = bound(*args, **kwargs)
        observed["bounds"].append(actual)
        return actual

    monkeypatch.setattr(sparse_pairs, "splu", factor)
    monkeypatch.setattr(sparse_pairs, "eigsh", eigen)
    monkeypatch.setattr(sparse_mass_range, "lsmr", range_solve)
    monkeypatch.setattr(sparse_admission, "_positive_bound", admission)
    model = compiled(document(120, False) if repeated else benchmark_model(), POLICY)
    definition = MassDefinition.model_validate(
        mass(120) if repeated else dict(nodal=[dict(node_id="node:j", mass_kg=1000)])
    )
    settings = ModalSettings(
        modes=4 if repeated else 3,
        method="reciprocal_sparse_coordinate/1",
        verification="sparse_inertia/1",
    )
    frozen = freeze_modal_inputs(
        model, ModalInput(case_id="modal:1", mass=definition, settings=settings)
    )
    assert frozen.solver_diagnostics_version == "native-modal-sparse-diagnostics/1"
    result = solve_modal(model, definition, settings).result
    d = result.solver_diagnostics
    assert d.version == frozen.solver_diagnostics_version
    assert d.arpack_inverse_applications == observed["arpack"]
    assert d.refinement_inverse_applications == observed["refinement"]
    assert d.inverse_applications == observed["arpack"] + observed["refinement"]
    assert d.pair_factor_nnz == observed["factor_nnz"]
    assert d.stiffness.model_dump() == vars(observed["bounds"][0])
    assert d.active_mass.model_dump() == vars(observed["bounds"][1])
    if repeated:
        assert d.refinement_steps == 1 and d.projected_modes == 4
        assert d.range_iterations_xyz[1:] == (0, 0)
        assert (d.range_iterations_xyz[0], d.range_condition_estimates_xyz[0]) == observed["range"][
            0
        ]
    else:
        assert d.refinement_steps == 0 and d.projected_modes == 0
        assert (
            list(zip(d.range_iterations_xyz, d.range_condition_estimates_xyz, strict=True))
            == observed["range"]
        )


def test_dense_legacy_diagnostics_are_omitted():
    model = compiled(benchmark_model(), POLICY)
    definition = MassDefinition(nodal=[dict(node_id="node:j", mass_kg=1000)])
    analysis = ModalInput(case_id="modal:1", mass=definition, settings=ModalSettings(modes=3))
    frozen = freeze_modal_inputs(model, analysis)
    assert "solver_diagnostics_version" not in frozen.model_dump(mode="json")
    result = solve_modal(model, definition, analysis.settings).result
    assert "solver_diagnostics" not in result.model_dump(mode="json")
