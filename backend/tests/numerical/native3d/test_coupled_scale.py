"""Independent physical branch/subspace checks before installed scale trials."""

import pytest

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.domain.modal import ModalInput, ModalModeSummary, ModalRawResult
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import compiled
from tests.r13_coupled_cases import check_modes, document, mass


@pytest.mark.parametrize(
    "count,coupled",
    [
        (4, False),
        (12, False),
        (40, False),
        (120, False),
        (4, True),
        (12, True),
        (40, True),
    ],
)
def test_physical_coupled_branch_and_repeated_subspace(count, coupled):
    model = compiled(document(count, coupled), POLICY)
    definition = MassDefinition.model_validate(mass(count))
    settings = ModalSettings(
        modes=4, method="reciprocal_sparse_coordinate/1", verification="sparse_inertia/1"
    )
    frozen = freeze_modal_inputs(
        model, ModalInput(case_id="modal:1", mass=definition, settings=settings)
    )
    state = solve_modal(model, definition, settings)
    raw = ModalRawResult(input_hash=contract_hash(frozen), result=state.result)
    assert verify_modal_result(model, frozen, raw).status == "passed"
    summaries = [ModalModeSummary.from_mode(m) for m in state.result.modes]
    rows = {
        summary.mode_id: [
            dict(node_id=d.node_id, dof=d.dof, amplitude=value)
            for d, value in zip(model.dof_map.entries, mode.shape, strict=True)
        ]
        for summary, mode in zip(summaries, state.result.modes, strict=True)
    }
    check_modes(count, coupled, summaries, rows)


def test_repeated_group_request_cannot_be_truncated():
    model = compiled(document(12, False), POLICY)
    with pytest.raises(BackendError) as exc:
        solve_modal(
            model,
            MassDefinition.model_validate(mass(12)),
            ModalSettings(
                modes=1, method="reciprocal_sparse_coordinate/1", verification="sparse_inertia/1"
            ),
        )
    assert exc.value.code == "MODAL_REPEATED_GROUP_TRUNCATED"
