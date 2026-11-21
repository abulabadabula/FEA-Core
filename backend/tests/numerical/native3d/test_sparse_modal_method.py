import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.domain.modal import ModalInput, ModalRawResult
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.solvers.native.advanced3d.common import dependency
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.connected3d.verification import POLICY, floor_benchmark
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled

SPARSE = "reciprocal_sparse_coordinate/1"
DENSE = "reciprocal_symmetric_dense/1"


@pytest.mark.parametrize("kind", ["tip", "self", "floor"])
def test_explicit_sparse_result_passes_independent_dense_quality(kind):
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
    settings = ModalSettings(modes=3, method=SPARSE)
    analysis = ModalInput(case_id="modal:1", mass=mass, settings=settings)
    frozen = freeze_modal_inputs(model, analysis)
    assert frozen.analysis.settings.method == SPARSE
    result = solve_modal(model, mass, settings).result
    assert result.method == SPARSE
    raw = ModalRawResult(input_hash=contract_hash(frozen), result=result)
    report = verify_modal_result(model, frozen, raw)
    assert report.status == "passed", [m for m in report.metrics if m.error > m.limit]
    dense = solve_modal(model, mass, ModalSettings(modes=3)).result
    assert [m.frequency_hz for m in result.modes] == pytest.approx(
        [m.frequency_hz for m in dense.modes], rel=1e-9
    )
    for a, b in zip(result.direction_mass, dense.direction_mass, strict=True):
        assert a.accessible_mass_kg == pytest.approx(b.accessible_mass_kg, rel=1e-9)
        assert a.captured_mass_kg == pytest.approx(b.captured_mass_kg, rel=1e-9)
    if kind == "tip":
        expected = np.sqrt(
            np.array([3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27, 200e9 * 0.01 / 3]) / 1000
        ) / (2 * np.pi)
        assert [m.frequency_hz for m in result.modes] == pytest.approx(expected, rel=1e-9)


def test_legacy_omitted_method_serialization_and_method_dependency():
    model = compiled(benchmark_model(), POLICY)
    mass = MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 1000},))
    legacy, dense, sparse = (
        ModalSettings(modes=3),
        ModalSettings(modes=3, method=DENSE),
        ModalSettings(modes=3, method=SPARSE),
    )
    assert legacy.model_dump(mode="json") == dict(
        modes=3, max_reduced_dofs=600, residual_tolerance=1e-8, orthogonality_tolerance=1e-8
    )
    assert len({dependency(model, mass, s) for s in (legacy, dense, sparse)}) == 3
    assert solve_modal(model, mass, legacy).result.method == DENSE


def test_wrong_reported_method_cannot_pass_quality():
    model = compiled(benchmark_model(), POLICY)
    analysis = ModalInput(
        case_id="modal:1",
        mass=MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 1000},)),
        settings=ModalSettings(modes=3, method=SPARSE),
    )
    frozen = freeze_modal_inputs(model, analysis)
    result = solve_modal(model, analysis.mass, analysis.settings).result
    with pytest.raises(ValidationError, match="MODAL_RESULT_DIAGNOSTICS_BINDING"):
        ModalRawResult(
            input_hash=contract_hash(frozen), result=result.model_copy(update={"method": DENSE})
        )
    # Historical omission must not bypass the independent method binding either.
    raw = ModalRawResult(
        input_hash=contract_hash(frozen),
        result=result.model_copy(update={"method": DENSE, "solver_diagnostics": None}),
    )
    with pytest.raises(BackendError) as error:
        verify_modal_result(model, frozen, raw)
    assert error.value.code == "MODAL_QUALITY_BINDING"


def test_unknown_method_version_rejected():
    with pytest.raises(ValidationError):
        ModalSettings(modes=3, method="reciprocal_sparse_coordinate/2")


def test_sparse_failure_does_not_fall_back_to_dense(monkeypatch):
    def refuse(*args, **kwargs):
        raise BackendError("SPARSE_ADMISSION_UNRESOLVED", "test refusal")

    monkeypatch.setattr("fea_backend.solvers.native.advanced3d.modal.admitted_pairs", refuse)
    model = compiled(benchmark_model(), POLICY)
    mass = MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 1000},))
    with pytest.raises(BackendError) as error:
        solve_modal(model, mass, ModalSettings(modes=3, method=SPARSE))
    assert error.value.code == "SPARSE_ADMISSION_UNRESOLVED"
