"""Numerical frozen-modal reuse. Authorization and durable publication belong to callers."""

from typing import Any

import numpy as np

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.inelastic3d import ModalHistorySettings
from fea_backend.domain.modal import FrozenModalInput, ModalRawResult
from fea_backend.domain.serialization import contract_hash
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.history_quality import verify_history
from fea_backend.solvers.native.advanced3d.common import check_cancel, source_hash
from fea_backend.solvers.native.advanced3d.mass import assemble_mass
from fea_backend.solvers.native.advanced3d.modal import ModalState
from fea_backend.solvers.native.advanced3d.time_history import integrate_modal_history
from fea_backend.solvers.native.shell.kernel import assemble


def run_saved_modal_history(
    model: AnalysisModel,
    frozen: FrozenModalInput,
    raw: ModalRawResult,
    settings: ModalHistorySettings,
    *,
    cancelled: Any = None,
) -> dict[str, Any]:
    """Rebuild K/M and verify frozen modes without invoking an eigen solve."""
    frozen = FrozenModalInput.model_validate(frozen.model_dump(mode="json"))
    raw = ModalRawResult.model_validate(raw.model_dump(mode="json"))
    settings = ModalHistorySettings.model_validate(settings.model_dump(mode="json"))
    runtime = source_hash()
    check_cancel(cancelled)
    if settings.mass != frozen.analysis.mass or settings.modal != frozen.analysis.settings:
        raise BackendError("HISTORY_DEPENDENCY_MISMATCH", "History mass/modal settings differ")
    quality = verify_modal_result(model, frozen, raw, cancelled=cancelled)
    if quality.status != "passed":
        raise BackendError("HISTORY_MODAL_QUALITY_FAILED", "Frozen modal quality failed")
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        K, _, _, _, _ = assemble(model, None, False)
        state = ModalState(
            result=raw.result,
            stiffness=K,
            mass=assemble_mass(model, settings.mass).matrix,
            shapes=np.asarray([mode.shape for mode in raw.result.modes], dtype=np.float64).T,
        )
        result = integrate_modal_history(model, settings, state, cancelled=cancelled)
        history_quality = verify_history(model, settings, state, result, cancelled=cancelled)
    check_cancel(cancelled)
    if runtime != source_hash():
        raise BackendError("RUNTIME_SOURCE_CHANGED", "Source changed during history integration")
    return dict(
        schema_version="fea-saved-modal-history/1",
        execution="local_numerical_api",
        modal_input_hash=contract_hash(frozen),
        modal_raw_hash=contract_hash(raw),
        settings_hash=contract_hash(settings),
        runtime_source_hash=runtime,
        modal_quality=quality.model_dump(mode="json"),
        history_quality=history_quality,
        result=result,
    )
