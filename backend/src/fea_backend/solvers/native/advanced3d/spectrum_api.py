"""Verified reuse of a frozen raw modal dependency; no eigen re-solve or job API."""

from typing import Any

import numpy as np
from pydantic import ValidationError

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.modal import ModalRawResult
from fea_backend.domain.spectrum import (
    FrozenSpectrumInput,
    SpectrumRawResult,
    VerifiedSpectrumResult,
)
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal_inputs import contract_hash
from fea_backend.postprocessing.spectrum import checked_spectrum_dependency, verify_spectrum_result
from fea_backend.solvers.native.advanced3d.common import check_cancel
from fea_backend.solvers.native.advanced3d.mass import assemble_mass
from fea_backend.solvers.native.advanced3d.modal import ModalState
from fea_backend.solvers.native.advanced3d.spectrum import solve_spectrum
from fea_backend.solvers.native.shell.kernel import assemble


def run_verified_spectrum(
    model: AnalysisModel,
    frozen: FrozenSpectrumInput,
    modal_raw: ModalRawResult,
    *,
    cancelled: Any = None,
) -> VerifiedSpectrumResult:
    """Rebuild matrices from frozen model; caller-provided ModalState is never trusted.

    A persisted dependency still needs application authorization, lifecycle checks
    and task fencing. This local numerical API intentionally has no DB access.
    """
    check_cancel(cancelled)
    try:
        frozen = FrozenSpectrumInput.model_validate(frozen.model_dump(mode="json"))
        modal_raw = ModalRawResult.model_validate(modal_raw.model_dump(mode="json"))
    except ValidationError as exc:
        raise BackendError("SPECTRUM_INPUT_INVALID", "Invalid frozen spectrum dependency") from exc
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            actual, modal_quality = checked_spectrum_dependency(
                model, frozen.modal, modal_raw, frozen.settings, cancelled=cancelled
            )
            if actual != frozen:
                raise BackendError(
                    "SPECTRUM_DEPENDENCY_MISMATCH", "Frozen modal dependency differs"
                )
            K, _, _, _, _ = assemble(model, None, False)
            M = assemble_mass(model, frozen.modal.analysis.mass).matrix
            state = ModalState(
                result=modal_raw.result,
                stiffness=K,
                mass=M,
                shapes=np.asarray([m.shape for m in modal_raw.result.modes]).T,
            )
            result = solve_spectrum(
                model,
                state,
                frozen.modal.analysis.mass,
                frozen.modal.analysis.settings,
                frozen.settings,
                cancelled=cancelled,
            )
            raw = SpectrumRawResult(
                input_hash=contract_hash(frozen),
                modal_raw_hash=frozen.modal_raw_hash,
                result=result,
            )
            quality = verify_spectrum_result(model, frozen, modal_raw, raw, cancelled=cancelled)
            if quality.status != "passed":
                raise BackendError("SPECTRUM_QUALITY_FAILED", "Independent spectrum quality failed")
            check_cancel(cancelled)
            return VerifiedSpectrumResult(
                frozen=frozen, raw=raw, modal_quality=modal_quality, quality=quality
            )
    except (np.linalg.LinAlgError, FloatingPointError, OverflowError) as exc:
        raise BackendError("SPECTRUM_NUMERICS", "Unresolved spectrum arithmetic") from exc
