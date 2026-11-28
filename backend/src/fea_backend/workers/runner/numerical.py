import hashlib
import json
import sys
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from fea_backend.domain.contracts import ResultField
from fea_backend.domain.execution import (
    AnyResultHeader,
    ChildOutcome,
    ModalResultHeader,
    ProcessMeasurements,
    ProgressEvent,
    ResultHeader,
    SolveContext,
)
from fea_backend.errors import BackendError
from fea_backend.telemetry import LOGGER, log_event
from fea_backend.workers.monitor.process import run_process


def read_small(path: Path, maximum: int) -> bytes:
    if path.is_symlink() or path.is_junction() or path.stat().st_nlink != 1:
        raise BackendError("OUTPUT_INVALID", "Numerical output must be a private regular file")
    with path.open("rb") as stream:
        value = stream.read(maximum + 1)
    if len(value) > maximum:
        raise BackendError("OUTPUT_LIMIT", "Numerical metadata exceeds size limit")
    return value


def hash_file(path: Path) -> str:
    if path.is_symlink() or path.is_junction() or path.stat().st_nlink != 1 or not path.is_file():
        raise BackendError("OUTPUT_INVALID", "Numerical output must be a private regular file")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1048576):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def validate_output(context: SolveContext, directory: Path) -> AnyResultHeader:
    """Rows are validated in constant memory; no parent copy of the result arrays."""
    try:
        outcome = ChildOutcome.model_validate_json(read_small(directory / "outcome.json", 1024))
        if outcome.error_code is not None:
            raise BackendError(outcome.error_code, "Numerical child reported failure")
        header_data = read_small(directory / "header.json", 8388608)
        if context.plan.request.kind == "modal":
            from fea_backend.workers.modal import validate_modal_output

            return validate_modal_output(
                context, directory, ModalResultHeader.model_validate_json(header_data)
            )
        header = ResultHeader.model_validate_json(header_data)
        manifest, metadata, plan = header.manifest, header.normalization, context.plan
        assert plan.execution is not None
        settings = plan.execution.settings.postprocessing
        assert settings is not None
        field_path = directory / (
            "fields.bin" if header.fields_encoding == "fea-indexed-npy/1" else "fields.jsonl"
        )
        if (
            (manifest.result_id, manifest.revision_id, manifest.plan_id, manifest.attempt_id)
            != (context.result_id, plan.revision_id, plan.plan_id, context.attempt_id)
            or (manifest.engine, manifest.engine_version, manifest.adapter_version)
            != (plan.solver.engine, plan.solver.engine_version, plan.solver.adapter_version)
            or metadata.revision_hash != plan.revision_hash
            or metadata.plan_hash != plan.plan_hash
            or metadata.compiled_hash != plan.execution.compiled_hash
            or metadata.mesh != plan.execution.mesh
            or metadata.implementation_hash != settings.implementation_hash
            or metadata.version != settings.version
            or metadata.policy_hash
            != "sha256:"
            + hashlib.sha256(
                json.dumps(
                    settings.model_dump(mode="json"),
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode()
            ).hexdigest()
            or header.field_rows > settings.max_field_rows
            or hash_file(directory / "raw.json") != manifest.raw_checksum
            or hash_file(field_path) != header.fields_checksum
        ):
            raise BackendError("RESULT_INTEGRITY_INVALID", "Child output provenance differs")
        count = 0
        if header.fields_encoding == "fea-indexed-npy/1":
            from fea_backend.application.result_queries.codec import read_file_rows
            from fea_backend.domain.result_layouts import FieldBlockIndex

            assert header.fields_index is not None
            binding = FieldBlockIndex(
                result_id=context.result_id,
                revision_id=plan.revision_id,
                plan_id=plan.plan_id,
                attempt_id=context.attempt_id,
                compiled_hash=plan.execution.compiled_hash,
                mesh_hash=plan.execution.mesh.mesh_hash if plan.execution.mesh else None,
                row_count=0,
                blocks=(),
            )
            count = sum(
                1
                for _ in read_file_rows(field_path, header.fields_index, header.field_rows, binding)
            )
        else:
            with field_path.open("rb") as stream:
                while line := stream.readline(65537):
                    if len(line) > 65536 or not line.endswith(b"\n"):
                        raise BackendError("OUTPUT_INVALID", "Invalid normalized field row")
                    ResultField.model_validate_json(line)
                    count += 1
                    if count > header.field_rows:
                        raise BackendError("RESULT_INTEGRITY_INVALID", "Unexpected normalized rows")
        if count != header.field_rows or header.quality == "failed":
            raise BackendError("RESULT_QUALITY_FAILED", "Normalized result cannot be published")
        return header
    except (OSError, ValidationError):
        raise BackendError("OUTPUT_INVALID", "Incomplete or invalid numerical output") from None


def execute(
    context: SolveContext,
    directory: Path,
    cancel: Callable[[], bool] = lambda: False,
    progress: Callable[[ProgressEvent], None] = lambda _: None,
) -> tuple[AnyResultHeader, ProcessMeasurements]:
    """directory must be a new private attempt directory; caller owns cleanup/lifecycle."""
    directory.mkdir(parents=False, exist_ok=False)
    output = directory / "output"
    output.mkdir()
    data = context.model_dump_json().encode()
    if len(data) > 16777216:
        raise BackendError("SOLVE_CONTEXT_INVALID", "Solve context exceeds size limit")
    context_path = directory / "context.json"
    context_path.write_bytes(data)
    last: ProgressEvent | None = None

    def tick() -> None:
        nonlocal last
        try:
            data = read_small(output / "progress.jsonl", 8192)
            if not data.endswith(b"\n"):
                return
            current = ProgressEvent.model_validate_json(data.splitlines()[-1])
        except (OSError, ValidationError):
            return
        if current != last:
            progress(current)
            last = current

    measurements = run_process(
        (sys.executable, "-I", "-m", "fea_backend.workers.child", str(context_path)),
        output,
        context.limits,
        cancel,
        tick,
    )
    log_event(
        LOGGER,
        "worker_measurements",
        elapsed_ms=measurements.elapsed_ms,
        cpu_ms=measurements.cpu_ms,
        peak_memory_bytes=measurements.peak_memory_bytes,
        output_bytes=measurements.output_bytes,
        error_code=measurements.error_code,
    )
    if measurements.error_code is not None:
        raise BackendError(measurements.error_code, "Numerical process stopped before publication")
    outcome = ChildOutcome.model_validate_json(read_small(output / "outcome.json", 8192))
    measurements = measurements.model_copy(update={"timings_ms": {
        **outcome.timings_ms, "process_total": measurements.elapsed_ms,
        "process_bootstrap": max(0, measurements.elapsed_ms - outcome.timings_ms.get("child_total", 0)),
    }})
    return validate_output(context, output), measurements
