"""Physical bending DOFs, independent flexibility/slope and complete quality."""

import json

import pytest

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.domain.modal import ModalInput, ModalModeSummary, ModalRawResult
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import compiled
from tests.evidence import completion_evidence
from tests.r13_bending_cases import TOTAL_MASS, check_modes, document, mass


@pytest.mark.parametrize(
    "count,verification",
    [
        (4, "sparse_inertia/1"),
        (8, "sparse_inertia/1"),
        (16, "dense_spectral/1"),
        (32, "dense_spectral/1"),
        (16, "sparse_inertia/1"),
        (32, "sparse_inertia/1"),
    ],
)
def test_bending_rotation_recovery_and_complete_quality(count, verification):
    model = compiled(document(count), POLICY)
    definition = MassDefinition.model_validate(mass(count))
    settings = ModalSettings(
        modes=3, method="reciprocal_sparse_coordinate/1", verification=verification
    )
    frozen = freeze_modal_inputs(
        model, ModalInput(case_id="modal:1", mass=definition, settings=settings)
    )
    result = solve_modal(model, definition, settings).result
    raw = ModalRawResult(input_hash=contract_hash(frozen), result=result)
    report = verify_modal_result(model, frozen, raw)
    assert report.status == "passed"
    assert report.reference_version == verification
    summaries = [ModalModeSummary.from_mode(mode) for mode in result.modes]
    rows = {
        summary.mode_id: [
            dict(node_id=d.node_id, dof=d.dof, amplitude=value)
            for d, value in zip(model.dof_map.entries, mode.shape, strict=True)
        ]
        for summary, mode in zip(summaries, result.modes, strict=True)
    }
    checks = check_modes(count, summaries, rows)
    d = result.solver_diagnostics
    assert d.reduced_dofs == 2 * count and d.finite_modes == d.massless_dofs == count
    assert result.direction_mass[1].accessible_mass_kg == pytest.approx(TOTAL_MASS, rel=1e-9)
    assert d.range_iterations_xyz[0] == d.range_iterations_xyz[2] == 0
    (completion_evidence("R13") / f"bending-{count}.json").write_text(
        json.dumps(
            dict(
                stations=count,
                checks=checks,
                diagnostics=d.model_dump(mode="json"),
                quality=report.model_dump(mode="json"),
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "count,code",
    [
        (64, "SPARSE_MODAL_RESIDUAL"),
    ],
)
def test_unresolved_bending_scale_is_refused_without_fallback(count, code):
    model = compiled(document(count), POLICY)
    definition = MassDefinition.model_validate(mass(count))
    settings = ModalSettings(
        modes=3, method="reciprocal_sparse_coordinate/1", verification="sparse_inertia/1"
    )
    frozen = freeze_modal_inputs(
        model, ModalInput(case_id="modal:1", mass=definition, settings=settings)
    )
    with pytest.raises(BackendError) as exc:
        result = solve_modal(model, definition, settings).result
        verify_modal_result(
            model, frozen, ModalRawResult(input_hash=contract_hash(frozen), result=result)
        )
    assert exc.value.code == code
    (completion_evidence("R13") / f"bending-refused-{count}.json").write_text(
        json.dumps(
            dict(
                stations=count,
                method=settings.method,
                verification=settings.verification,
                code=exc.value.code,
                published=False,
            )
        ),
        encoding="utf-8",
    )


def test_sparse_dense_reference_rejects_false_reported_residual():
    model = compiled(document(16), POLICY)
    definition = MassDefinition.model_validate(mass(16))
    settings = ModalSettings(
        modes=3, method="reciprocal_sparse_coordinate/1", verification="dense_spectral/1"
    )
    frozen = freeze_modal_inputs(
        model, ModalInput(case_id="modal:1", mass=definition, settings=settings)
    )
    result = solve_modal(model, definition, settings).result
    corrupted = result.model_copy(
        update={
            "modes": (
                result.modes[0].model_copy(update={"residual_relative": 0.01}),
                *result.modes[1:],
            )
        }
    )
    report = verify_modal_result(
        model, frozen, ModalRawResult(input_hash=contract_hash(frozen), result=corrupted)
    )
    assert report.status == "failed"
    metric = next(m for m in report.metrics if m.name == "reported_residual" and m.mode_index == 1)
    assert metric.limit == 1e-12 and metric.error > metric.limit
