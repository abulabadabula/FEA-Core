"""Explicit compiled-model API: local numerical analysis, no production-job publication."""

from typing import Any

import numpy as np

from fea_backend.domain.advanced3d import (
    AdvancedDocument,
    AdvancedRequest,
    AdvancedResult,
    SpectrumResult,
)
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.modal import ModalInput, ModalRawResult
from fea_backend.domain.serialization import content_hash
from fea_backend.domain.spectrum_quality import SpectrumQualityReport
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.postprocessing.spectrum import freeze_spectrum_inputs
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.advanced3d.common import check_cancel, dependency, source_hash
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.advanced3d.pdelta import solve_pdelta
from fea_backend.solvers.native.advanced3d.spectrum_api import run_verified_spectrum


def run(model: AnalysisModel, request: AdvancedRequest, *, cancelled: Any = None) -> AdvancedResult:
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _run(model, request, cancelled=cancelled)
    except (FloatingPointError, OverflowError) as exc:
        raise BackendError("NONFINITE_RESULT", "Nonfinite advanced numerical arithmetic") from exc
    except np.linalg.LinAlgError as exc:
        raise BackendError(
            "ADVANCED_FACTORIZATION_FAILED", "Numerical factorization failed"
        ) from exc


def _run(model: AnalysisModel, request: AdvancedRequest, *, cancelled: Any) -> AdvancedResult:
    check_cancel(cancelled)
    runtime = source_hash()
    modal = None
    spectra: tuple[SpectrumResult, ...] = ()
    spectrum_quality: tuple[SpectrumQualityReport, ...] = ()
    if request.modal is not None:
        assert request.mass is not None
        frozen = freeze_modal_inputs(
            model,
            ModalInput(case_id="local:modal", mass=request.mass, settings=request.modal),
            cancelled=cancelled,
        )
        state = solve_modal(model, request.mass, request.modal, cancelled=cancelled)
        quality = verify_modal_result(
            model,
            frozen,
            ModalRawResult(input_hash=contract_hash(frozen), result=state.result),
            cancelled=cancelled,
        )
        if quality.status != "passed":
            raise BackendError("MODAL_QUALITY_FAILED", "Independent modal quality gate failed")
        modal = state.result
        modal_raw = ModalRawResult(input_hash=contract_hash(frozen), result=state.result)
        verified = tuple(
            run_verified_spectrum(
                model,
                freeze_spectrum_inputs(model, frozen, modal_raw, s, cancelled=cancelled),
                modal_raw,
                cancelled=cancelled,
            )
            for s in request.spectra
        )
        spectra = tuple(v.raw.result for v in verified)
        spectrum_quality = tuple(v.quality for v in verified)
    nonlinear = (
        solve_pdelta(model, request.p_delta, cancelled=cancelled)
        if request.p_delta is not None
        else ()
    )
    check_cancel(cancelled)
    if runtime != source_hash():
        raise BackendError("RUNTIME_SOURCE_CHANGED", "Numerical source changed during execution")
    return AdvancedResult(
        spectrum_quality=spectrum_quality,
        input_hash=dependency(model, request, runtime),
        runtime_source_hash=runtime,
        compiled_hash=model.compiled_hash,
        dof_keys=tuple((e.node_id, e.dof) for e in model.dof_map.entries),
        modal=modal,
        spectra=spectra,
        p_delta=nonlinear,
    )


def analyze(document: AdvancedDocument, *, cancelled: Any = None) -> AdvancedResult:
    compiled = compile_model(
        document.model,
        CompileRequest(
            revision_id=document.revision_id,
            revision_hash=content_hash(document.model),
            settings=document.compiler,
        ),
    )
    if compiled.model is None:
        raise BackendError("ADVANCED_COMPILATION_FAILED", str(compiled.report.issues))
    return run(compiled.model, document.analysis, cancelled=cancelled)
