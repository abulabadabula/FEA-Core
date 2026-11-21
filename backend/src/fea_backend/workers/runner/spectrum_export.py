"""Local conversion boundary reusable by a future durable spectrum export task."""

import hashlib
import json
import os
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError

from fea_backend.domain.execution import ProcessLimits, ProcessMeasurements
from fea_backend.domain.exports import EXPORT_MAX_BYTES, EXPORT_MEMORY_MIB, EXPORT_WALL_MS
from fea_backend.domain.spectrum_csv import SpectrumCSVReceipt
from fea_backend.domain.spectrum_exchange import SPECTRUM_EXCHANGE_BYTES
from fea_backend.errors import BackendError
from fea_backend.workers.monitor.process import run_process
from fea_backend.workers.runner.numerical import read_small


def convert_spectrum_csv(
    source: Path,
    destination: Path,
    *,
    cancel: Callable[[], bool] = lambda: False,
    wall_seconds: float = EXPORT_WALL_MS / 1000,
    export_job_id: UUID | None = None,
    export_attempt_id: UUID | None = None,
) -> tuple[SpectrumCSVReceipt, ProcessMeasurements]:
    if not 0 < wall_seconds <= EXPORT_WALL_MS / 1000 or (export_job_id is None) != (
        export_attempt_id is None
    ):
        raise BackendError("EXPORT_INPUT_INVALID", "Bounded paired conversion context required")
    deadline = time.monotonic() + wall_seconds

    def check() -> None:
        if cancel():
            raise BackendError("CANCELLED", "Spectrum CSV conversion cancelled")
        if time.monotonic() >= deadline:
            raise BackendError("WALL_TIME_LIMIT", "Conversion deadline elapsed")

    check()
    source, destination = Path(source).resolve(), Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise BackendError("EXPORT_DESTINATION_EXISTS", "Destination must be a new file")
    try:
        with tempfile.TemporaryDirectory(
            prefix=".fea-spectrum-csv-", dir=destination.parent
        ) as temp:
            private = Path(temp).resolve()
            if private.parent != destination.parent.resolve():
                raise BackendError("EXPORT_FILESYSTEM_ERROR", "Private directory scope differs")
            snapshot = private / "exchange.json"
            source_hash, count = hashlib.sha256(), 0
            with source.open("rb") as input_stream, snapshot.open("xb") as copied:
                while chunk := input_stream.read(65_536):
                    check()
                    count += len(chunk)
                    if count > SPECTRUM_EXCHANGE_BYTES:
                        raise BackendError("EXPORT_INPUT_LIMIT", "Spectrum exchange is too large")
                    source_hash.update(chunk)
                    copied.write(chunk)
            output = private / "output"
            output.mkdir()
            check()
            measurements = run_process(
                (
                    sys.executable,
                    "-I",
                    "-m",
                    "fea_backend.workers.spectrum_export_child",
                    str(snapshot),
                    str(export_job_id) if export_job_id else "",
                    str(export_attempt_id) if export_attempt_id else "",
                ),
                output,
                ProcessLimits(
                    wall_seconds=deadline - time.monotonic(),
                    cpu_seconds=deadline - time.monotonic(),
                    memory_mib=EXPORT_MEMORY_MIB,
                    output_bytes=EXPORT_MAX_BYTES + 4096,
                ),
                cancel,
            )
            check()
            if measurements.error_code is not None:
                raise BackendError(measurements.error_code, "Spectrum CSV process failed")
            data = json.loads(read_small(output / "outcome.json", 4096))
            if not isinstance(data, dict):
                raise BackendError("EXPORT_OUTPUT_INVALID", "Invalid writer outcome")
            if data.get("error_code"):
                raise BackendError(data["error_code"], "Spectrum CSV input or scope refused")
            receipt = SpectrumCSVReceipt.model_validate(data)
            result = output / "export.csv"
            if result.is_symlink() or result.is_junction():
                raise BackendError("EXPORT_OUTPUT_INVALID", "Output links refused")
            checksum, count = hashlib.sha256(), 0
            with result.open("rb") as stream:
                while chunk := stream.read(65_536):
                    check()
                    count += len(chunk)
                    if count > EXPORT_MAX_BYTES:
                        raise BackendError("EXPORT_BYTE_LIMIT", "Spectrum CSV is too large")
                    checksum.update(chunk)
            if (
                receipt.export_job_id != export_job_id
                or receipt.export_attempt_id != export_attempt_id
                or receipt.source_exchange_checksum != "sha256:" + source_hash.hexdigest()
                or receipt.byte_length != count
                or receipt.checksum != "sha256:" + checksum.hexdigest()
            ):
                raise BackendError("EXPORT_OUTPUT_INVALID", "Spectrum CSV integrity differs")
            check()
            # Same-directory temporary workspace permits exclusive atomic publication.
            # An existing file is never replaced, including a create-after-check race.
            with result.open("r+b") as synced_output:
                os.fsync(synced_output.fileno())
            os.link(result, destination)
            return receipt, measurements
    except FileExistsError:
        raise BackendError("EXPORT_DESTINATION_EXISTS", "Destination must be a new file") from None
    except (ValidationError, ValueError):
        raise BackendError("EXPORT_OUTPUT_INVALID", "Invalid conversion outcome") from None
    except OSError:
        raise BackendError(
            "EXPORT_FILESYSTEM_ERROR", "Unable to read or write conversion files"
        ) from None
