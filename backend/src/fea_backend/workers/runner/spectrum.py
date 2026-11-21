"""Bounded isolated spectrum execution; queue owner retains publication authority."""

import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from uuid import UUID

    from fea_backend.application.result_queries.modal import ModalQueries
    from fea_backend.domain.contracts import AnalysisModel
    from fea_backend.domain.execution import ProcessLimits
    from fea_backend.domain.security import AuthenticatedIdentity
    from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery

from pydantic import ValidationError

from fea_backend.domain.execution import ChildOutcome, ProcessMeasurements
from fea_backend.domain.serialization import contract_hash
from fea_backend.domain.spectrum import VerifiedSpectrumResult
from fea_backend.errors import BackendError
from fea_backend.workers.monitor.process import run_process
from fea_backend.workers.runner.numerical import read_small
from fea_backend.workers.spectrum_child import CONTEXT_BYTES, SpectrumSolveContext


def validate_spectrum_output(context: SpectrumSolveContext, output: Path) -> VerifiedSpectrumResult:
    try:
        outcome = ChildOutcome.model_validate_json(read_small(output / "outcome.json", 1024))
        if outcome.error_code:
            raise BackendError(outcome.error_code, "Spectrum child refused execution")
        value = VerifiedSpectrumResult.model_validate_json(
            read_small(output / "spectrum.json", context.limits.output_bytes)
        )
    except (OSError, ValidationError) as exc:
        raise BackendError("SPECTRUM_OUTPUT_INVALID", "Invalid spectrum child receipt") from exc
    if value.frozen != context.frozen or value.raw.modal_raw_hash != contract_hash(
        context.modal_raw
    ):
        raise BackendError("SPECTRUM_OUTPUT_INVALID", "Spectrum child dependency differs")
    return value


def execute_spectrum(
    context: SpectrumSolveContext,
    directory: Path,
    cancel: Callable[[], bool] = lambda: False,
) -> tuple[VerifiedSpectrumResult, ProcessMeasurements]:
    context = SpectrumSolveContext.model_validate(context.model_dump(mode="json"))
    data = context.model_dump_json().encode()
    if len(data) > CONTEXT_BYTES:
        raise BackendError("SPECTRUM_CONTEXT_INVALID", "Spectrum handoff exceeds input budget")
    directory.mkdir(parents=False, exist_ok=False)
    context_file = directory / "context.json"
    context_file.write_bytes(data)
    output = directory / "output"
    output.mkdir()
    measurements = run_process(
        (
            sys.executable,
            "-I",
            "-m",
            "fea_backend.workers.spectrum_child",
            str(context_file.resolve()),
        ),
        output,
        context.limits,
        cancel,
    )
    if measurements.error_code:
        raise BackendError(measurements.error_code, "Spectrum process stopped before completion")
    if cancel():
        raise BackendError("CANCELLED", "Spectrum execution cancelled before output acceptance")
    return validate_spectrum_output(context, output), measurements


def execute_saved_spectrum(
    queries: "ModalQueries",
    identity: "AuthenticatedIdentity",
    project: "UUID",
    result: "UUID",
    query: "SpectrumDependencyQuery",
    model: "AnalysisModel",
    limits: "ProcessLimits",
    directory: Path,
    cancel: Callable[[], bool] = lambda: False,
) -> tuple[VerifiedSpectrumResult, ProcessMeasurements]:
    """Resolve actual persisted parents, execute isolated, reauthorize before return.

    Internal worker utility only. Queue ownership/fencing and DB publication stay
    with its future durable task caller; a returned receipt is not a published job.
    """
    from fea_backend.application.result_queries.spectrum_parent import load_spectrum_parent

    if cancel():
        raise BackendError("CANCELLED", "Spectrum execution cancelled before parent read")
    before = queries.spectrum_dependency(identity, project, result, query)
    frozen, raw = load_spectrum_parent(queries, identity, project, result, query)
    value, measurements = execute_spectrum(
        SpectrumSolveContext(model=model, frozen=frozen, modal_raw=raw, limits=limits),
        directory,
        cancel,
    )
    if cancel():
        raise BackendError("CANCELLED", "Spectrum execution cancelled before acceptance")
    if queries.spectrum_dependency(identity, project, result, query) != before:
        raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Saved modal parent changed")
    return value, measurements
