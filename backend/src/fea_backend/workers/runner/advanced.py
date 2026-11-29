"""Shared OS-isolated execution for advanced kernels; not a durable queue or publisher."""

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from fea_backend.domain.advanced_tasks import AdvancedTaskContext
from fea_backend.domain.execution import ChildOutcome, ProcessMeasurements
from fea_backend.domain.history_index import HistoryArtifactIndex
from fea_backend.domain.material_static_task import MaterialStaticSummary
from fea_backend.domain.direct_history_task import DirectSummary
from fea_backend.domain.serialization import contract_hash
from fea_backend.errors import BackendError, DirectAttemptError, PDeltaAttemptError, AxialAttemptError, MaterialStaticAttemptError
from fea_backend.domain.material_static_diagnostics import MaterialStaticFailureReport
from fea_backend.domain.axial_diagnostics import AxialFailureReport
from fea_backend.domain.pdelta_diagnostics import PDeltaFailureReport
from fea_backend.domain.direct_diagnostics import DirectFailureReport
from fea_backend.workers.advanced_child import CONTEXT_BYTES
from fea_backend.workers.monitor.process import run_process
from fea_backend.workers.runner.numerical import read_small, hash_file


def execute_advanced(
    context: AdvancedTaskContext,
    directory: Path,
    cancel: Callable[[], bool] = lambda: False,
) -> tuple[dict[str, Any], ProcessMeasurements]:
    context = AdvancedTaskContext.model_validate(context.model_dump(mode="json"))
    encoded = context.model_dump_json().encode()
    if len(encoded) > CONTEXT_BYTES:
        raise BackendError("INPUT_INVALID", "Advanced context exceeds input budget")
    if cancel():
        raise BackendError("CANCELLED", "Advanced execution cancelled before start")
    directory.mkdir(parents=False, exist_ok=False)
    path = directory / "context.json"
    path.write_bytes(encoded)
    output = directory / "output"
    output.mkdir()
    measurements = run_process(
        (sys.executable, "-I", "-m", "fea_backend.workers.advanced_child", str(path.resolve())),
        output, context.limits, cancel,
    )
    return validate_advanced_output(context, output, measurements, cancel)


def validate_advanced_output(
    context: AdvancedTaskContext,
    output: Path,
    measurements: ProcessMeasurements,
    cancel: Callable[[], bool],
) -> tuple[dict[str, Any], ProcessMeasurements]:
    if measurements.error_code:
        raise BackendError(measurements.error_code, "Advanced process stopped before completion")
    if cancel():
        raise BackendError("CANCELLED", "Advanced execution cancelled before acceptance")
    try:
        outcome = ChildOutcome.model_validate_json(read_small(output / "outcome.json", 1024))
        if outcome.error_code:
            if (context.task.kind == "static_path" and context.task.production_source is not None
                    and (output / "material-static-failure.json").exists()):
                report = MaterialStaticFailureReport.model_validate_json(read_small(output / "material-static-failure.json", 65536))
                if (report.context_hash != contract_hash(context)
                        or not report.matches(context.task.production_source, outcome.error_code)):
                    raise BackendError("OUTPUT_INVALID", "Material-static failure trace binding differs")
                raise MaterialStaticAttemptError(outcome.error_code, report)
            if (context.task.kind == "unilateral_canonical" and context.task.production_source is not None
                    and (output / "axial-failure.json").exists()):
                report = AxialFailureReport.model_validate_json(read_small(output / "axial-failure.json", 65536))
                if (report.context_hash != contract_hash(context)
                        or not report.matches(context.task.production_source, outcome.error_code)):
                    raise BackendError("OUTPUT_INVALID", "Axial failure trace binding differs")
                raise AxialAttemptError(outcome.error_code, report)
            if (context.task.kind == "p_delta" and context.task.production_source is not None
                    and (output / "pdelta-failure.json").exists()):
                report = PDeltaFailureReport.model_validate_json(read_small(output / "pdelta-failure.json", 65536))
                if (report.context_hash != contract_hash(context)
                        or not report.matches(context.task.production_source, outcome.error_code)):
                    raise BackendError("OUTPUT_INVALID", "P-Delta failure trace binding differs")
                raise PDeltaAttemptError(outcome.error_code, report)
            if (context.task.kind == "direct_history" and context.task.production_source is not None
                    and (output / "direct-failure.json").exists()):
                report = DirectFailureReport.model_validate_json(read_small(output / "direct-failure.json", 65536))
                source = context.task.production_source
                grid = source.definition.settings.grid
                if (report.context_hash != contract_hash(context) or report.task_hash != contract_hash(source)
                        or report.revision_id != source.revision_id or report.compiled_hash != source.compiled_hash
                        or report.runtime_source_hash != context.runtime_source_hash
                        or report.diagnostic.error_code != outcome.error_code
                        or report.diagnostic.failed_step > grid.steps
                        or report.diagnostic.failed_time != report.diagnostic.failed_step * grid.dt
                        or len(report.diagnostic.iterations) > source.definition.settings.newton.max_iterations):
                    raise BackendError("OUTPUT_INVALID", "Direct failure trace binding differs")
                raise DirectAttemptError(outcome.error_code, report)
            raise BackendError(outcome.error_code, "Advanced numerical execution refused")
        indexed = context.task.kind == "modal_history" and context.task.durable_task_hash is not None
        material = context.task.kind == "static_path" and context.task.production_source is not None
        direct = context.task.kind == "direct_history" and context.task.production_source is not None
        result = json.loads(read_small(output / "advanced.json", min(4194304, context.limits.output_bytes)
                                      if indexed or material or direct else context.limits.output_bytes))
    except (OSError, ValidationError, ValueError) as exc:
        raise BackendError("OUTPUT_INVALID", "Invalid advanced child receipt") from exc
    if (
        not isinstance(result, dict)
        or result.get("schema_version") != "fea-advanced-task-receipt/1"
        or result.get("context_hash") != contract_hash(context)
        or result.get("runtime_source_hash") != context.runtime_source_hash
        or result.get("kind") != context.task.kind
        or result.get("qualification") != "unverified"
        or not isinstance(result.get("result"), dict)
    ):
        raise BackendError("OUTPUT_INVALID", "Advanced output lineage differs")
    if indexed:
        try:
            index = HistoryArtifactIndex.model_validate(result["history_index"])
            size = (output / "history.json").stat().st_size
            checksum = hash_file(output / "history.json")
        except (KeyError, ValueError, OSError) as exc:
            raise BackendError("OUTPUT_INVALID", "Invalid history child directory") from exc
        if (size != index.artifact_bytes or checksum != index.artifact_checksum
                or result.get("task_hash") != context.task.durable_task_hash):
            raise BackendError("OUTPUT_INVALID", "Indexed history child artifact differs")
    if material:
        try:
            summary = MaterialStaticSummary.model_validate(result["result"])
            target = output / "material-static.json"
            size, checksum = target.stat().st_size, hash_file(target)
        except (KeyError, ValueError, OSError) as exc:
            raise BackendError("OUTPUT_INVALID", "Invalid material-static child artifact") from exc
        if (summary.source != context.task.production_source or summary.artifact_bytes != size
                or summary.artifact_checksum != checksum):
            raise BackendError("OUTPUT_INVALID", "Material-static child artifact binding differs")
    if direct:
        try:
            direct_summary = DirectSummary.model_validate(result["result"])
            target = output / "direct-history.json"
            size, checksum = target.stat().st_size, hash_file(target)
        except (KeyError, ValueError, OSError) as exc:
            raise BackendError("OUTPUT_INVALID", "Invalid indexed direct-history artifact") from exc
        if (direct_summary.source != context.task.production_source
                or direct_summary.index.artifact_bytes != size or direct_summary.index.artifact_checksum != checksum):
            raise BackendError("OUTPUT_INVALID", "Indexed direct-history artifact binding differs")
    return result, measurements
