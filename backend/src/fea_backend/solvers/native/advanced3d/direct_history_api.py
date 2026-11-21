"""Checked direct Newmark execution with streaming replay of every committed internal step."""

from typing import Any
import math

from fea_backend.domain.direct_history import DirectHistoryRaw, DirectHistoryReceipt
from fea_backend.domain.direct_diagnostics import DirectIterationTrace, DirectStepDiagnostic
from fea_backend.errors import BackendError, DirectNumericalError
from fea_backend.postprocessing.direct_history import DirectHistoryReplay
from fea_backend.solvers.native.advanced3d.common import check_cancel, source_hash
from fea_backend.solvers.native.advanced3d.nonlinear import direct_history


def run_direct_history(model, settings, *, cancelled: Any = None) -> DirectHistoryReceipt:
    if settings.constitutive.shells:
        raise BackendError("DIRECT_LAYER_DYNAMICS_REQUIRES_R19_QUALIFICATION",
            "Production direct dynamics currently permits the sourced EB hinge subset only")
    runtime = source_hash()
    replay = DirectHistoryReplay(model, settings, cancelled)
    trace: list[DirectIterationTrace] = []
    current_step = 0
    def observe_iteration(step, iteration, residual, change, fraction):
        nonlocal current_step
        if step != current_step:
            current_step = step
            trace.clear()
        row = DirectIterationTrace(iteration=iteration,
            residual=residual if residual is not None and math.isfinite(residual) else None,
            displacement_change=change if math.isfinite(change) else None, accepted_fraction=fraction)
        if iteration == len(trace):
            trace.append(row)
        else:
            trace[iteration] = row
    try:
        raw = DirectHistoryRaw.model_validate(direct_history(model, settings, cancelled=cancelled,
            committed_observer=replay, iteration_observer=observe_iteration))
    except BackendError as exc:
        if (trace and replay.count == current_step and runtime == source_hash()
                and (exc.code.startswith("NONLINEAR_") or exc.code.startswith("MATERIAL_") or exc.code == "NONFINITE_RESULT")):
            raise DirectNumericalError(exc.code, DirectStepDiagnostic(error_code=exc.code,
                failed_step=current_step, failed_time=current_step * settings.grid.dt,
                last_committed_step=replay.count - 1, iterations=tuple(trace))) from exc
        raise
    quality = replay.finish(raw)
    check_cancel(cancelled)
    if runtime != source_hash():
        raise BackendError("RUNTIME_SOURCE_CHANGED", "Direct history implementation changed")
    return DirectHistoryReceipt(revision_id=model.revision_id, compiled_hash=model.compiled_hash,
        runtime_source_hash=runtime, dof_keys=tuple((e.node_id, e.dof) for e in model.dof_map.entries),
        raw=raw, quality=quality)
