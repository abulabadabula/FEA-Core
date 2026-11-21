"""Complete opt-in quality checks, independent of the selected solver output metrics."""

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.domain.modal import ModalInput, ModalRawResult
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.connected3d.verification import POLICY, floor_benchmark
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled


def fixture(kind="tip"):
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
    analysis = ModalInput(
        case_id="modal:1",
        mass=mass,
        settings=ModalSettings(
            method="reciprocal_sparse_coordinate/1", verification="sparse_inertia/1", modes=3
        ),
    )
    frozen = freeze_modal_inputs(model, analysis)
    raw = ModalRawResult(
        input_hash=contract_hash(frozen), result=solve_modal(model, mass, analysis.settings).result
    )
    return model, frozen, raw


@pytest.mark.parametrize("kind", ["tip", "self", "floor"])
def test_complete_sparse_gate_keeps_all_quality_checks(kind):
    model, frozen, raw = fixture(kind)
    report = verify_modal_result(model, frozen, raw)
    assert report.status == "passed", [m for m in report.metrics if m.error > m.limit]
    assert frozen.reference_version == report.reference_version == "sparse_inertia/1"
    assert report.sparse_reference.reduced_dofs == frozen.reduced_dofs
    assert len(report.sparse_reference.brackets) == 3
    names = {m.name for m in report.metrics}
    assert {
        "constraint_shape",
        "normalization",
        "eigen_residual",
        "modal_mass",
        "participation",
        "mass_orthogonality",
        "stiffness_orthogonality",
        "accessible_mass",
        "captured_mass",
        "eigenvalue_enclosure_relative",
    } <= names


def test_sparse_gate_does_not_call_dense_spectral_reference_or_convert_matrices(monkeypatch):
    from scipy.sparse import csc_matrix, csr_matrix

    model, frozen, raw = fixture()

    def forbidden(*args, **kwargs):
        raise AssertionError("Sparse quality path called a dense reference")

    monkeypatch.setattr("fea_backend.postprocessing.modal.modal_reference", forbidden)
    for cls in (csc_matrix, csr_matrix):
        monkeypatch.setattr(cls, "toarray", forbidden)
    assert verify_modal_result(model, frozen, raw).status == "passed"


@pytest.mark.parametrize(
    "fault", ["shape", "mass", "participation", "coverage", "frequency", "rank"]
)
def test_forged_green_solver_metrics_do_not_pass_sparse_quality(fault):
    model, frozen, raw = fixture()
    result = raw.result
    mode = result.modes[0]
    if fault == "shape":
        shape = np.array(mode.shape)
        shape[0] = 0.1
        mode = mode.model_copy(update={"shape": tuple(shape), "residual_relative": 0.0})
    elif fault == "mass":
        mode = mode.model_copy(update={"modal_mass_kg": mode.modal_mass_kg * 2})
    elif fault == "participation":
        mode = mode.model_copy(update={"participation_xyz": (100.0, 100.0, 100.0)})
    elif fault == "coverage":
        direction = result.direction_mass[0].model_copy(update={"accessible_mass_kg": 2.0})
        result = result.model_copy(
            update={"direction_mass": (direction, *result.direction_mass[1:])}
        )
    elif fault == "frequency":
        mode = mode.model_copy(update={"eigenvalue_rad2_s2": mode.eigenvalue_rad2_s2 * 2})
    else:
        result = result.model_copy(update={"resolved_finite_modes": 4})
    raw = raw.model_copy(
        update={"result": result.model_copy(update={"modes": (mode, *result.modes[1:])})}
    )
    try:
        report = verify_modal_result(model, frozen, raw)
    except BackendError:
        return
    assert report.status == "failed"


def test_frozen_reference_version_cannot_be_changed():
    model, frozen, raw = fixture()
    changed = frozen.model_copy(update={"reference_version": "dense_spectral/1"})
    with pytest.raises(BackendError):
        verify_modal_result(model, changed, raw)


def test_sparse_reference_failure_never_falls_back(monkeypatch):
    model, frozen, raw = fixture()

    def fail(*args, **kwargs):
        raise BackendError("MODAL_SPARSE_REFERENCE_UNRESOLVED", "deliberate refusal")

    monkeypatch.setattr("fea_backend.postprocessing.modal.sparse_modal_reference", fail)
    with pytest.raises(BackendError) as error:
        verify_modal_result(model, frozen, raw)
    assert error.value.code == "MODAL_SPARSE_REFERENCE_UNRESOLVED"


def test_legacy_omission_and_invalid_reference_settings():
    assert "verification" not in ModalSettings(modes=3).model_dump(mode="json")
    for changes in [
        dict(verification="sparse_inertia/1"),
        dict(method="reciprocal_sparse_coordinate/1", verification="sparse_inertia/1", modes=33),
        dict(verification="sparse_inertia/2"),
    ]:
        with pytest.raises(ValidationError):
            ModalSettings.model_validate(dict(modes=3) | changes)
