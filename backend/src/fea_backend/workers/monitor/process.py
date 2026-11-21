"""Bounded process monitoring. Callbacks run in the parent, never in numeric code."""

import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

from fea_backend.domain.execution import ProcessLimits, ProcessMeasurements
from fea_backend.errors import BackendError
from fea_backend.infrastructure.processes.windows import WindowsJob


def child_environment(directory: Path, threads: int) -> dict[str, str]:
    # An allowlist, not a copy with a handful of known secrets removed.
    environment = {
        key: value for key in ("SystemRoot", "WINDIR") if (value := os.environ.get(key)) is not None
    }
    environment.update(
        {
            "TEMP": str(directory),
            "TMP": str(directory),
            "MPLCONFIGDIR": str(directory / "mpl"),
            "MPLBACKEND": "Agg",
            "OMP_NUM_THREADS": str(threads),
            "OPENBLAS_NUM_THREADS": str(threads),
            "MKL_NUM_THREADS": str(threads),
            "NUMEXPR_NUM_THREADS": str(threads),
            "VECLIB_MAXIMUM_THREADS": str(threads),
            "BLIS_NUM_THREADS": str(threads),
            "OMP_THREAD_LIMIT": str(threads),
            "OMP_DYNAMIC": "FALSE",
            "MKL_DYNAMIC": "FALSE",
        }
    )
    return environment


def directory_bytes(directory: Path) -> int:
    total = 0
    # Solver output is flat; libraries may create a bounded private mpl directory.
    for root, dirs, files in os.walk(directory, followlinks=False):
        if len(dirs) + len(files) > 128:
            raise BackendError("OUTPUT_LIMIT", "Too many child output entries")
        for name in (*dirs, *files):
            path = Path(root) / name
            if path.is_symlink() or path.is_junction():
                raise BackendError("OUTPUT_INVALID", "Child output link rejected")
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except FileNotFoundError:
                continue  # a library may atomically replace a private cache file
        if len(Path(root).relative_to(directory).parts) > 3:
            raise BackendError("OUTPUT_LIMIT", "Child output nesting exceeded")
    return total


def run_process(
    argv: tuple[str, ...],
    directory: Path,
    limits: ProcessLimits,
    cancel: Callable[[], bool] = lambda: False,
    tick: Callable[[], None] = lambda: None,
) -> ProcessMeasurements:
    """argv is an internal trusted command, never an HTTP/model parameter.

    tick must be bounded; database heartbeat belongs on its own supervisor thread.
    On any exception the job handle closes and kills the complete process tree.
    """
    started = time.monotonic()
    log_count = 0
    log_lock = threading.Lock()

    def drain(fd: int) -> None:
        nonlocal log_count
        try:
            while data := os.read(fd, 8192):
                with log_lock:
                    log_count += len(data)
        finally:
            os.close(fd)

    readers: list[threading.Thread] = []
    code: str | None = None
    cancel_at: float | None = None
    cpu, peak, output = 0, 0, 0
    process = WindowsJob(
        argv,
        directory,
        child_environment(directory, limits.blas_threads),
        limits.memory_mib * 1048576,
        limits.cpu_seconds,
    )
    try:
        for fd in (process.stdout, process.stderr):
            duplicate = os.dup(fd)
            try:
                reader = threading.Thread(target=drain, args=(duplicate,), daemon=True)
                reader.start()
            except BaseException:
                os.close(duplicate)
                raise
            readers.append(reader)
        while True:
            now = time.monotonic()
            tick()
            cpu, peak, _ = process.measurements()
            output = directory_bytes(directory)
            with log_lock:
                logs = log_count
            if cancel() and cancel_at is None:
                code, cancel_at = "CANCELLED", now
                (directory / "cancel.signal").touch(exist_ok=True)
            if now - started >= limits.wall_seconds:
                code = "WALL_TIME_LIMIT"
            elif cpu >= limits.cpu_seconds * 1000:
                code = "CPU_TIME_LIMIT"
            elif logs > limits.log_bytes or output > limits.output_bytes:
                code = "OUTPUT_LIMIT"
            if code is not None and (
                cancel_at is None or code != "CANCELLED" or now - cancel_at >= limits.grace_seconds
            ):
                process.terminate_tree()
            exit_code = process.poll()
            if exit_code is not None:
                # Root exit does not imply its descendants stopped writing output.
                process.terminate_tree()
                break
            time.sleep(0.02)
        for reader in readers:
            reader.join(timeout=5)
        if any(reader.is_alive() for reader in readers):
            raise BackendError("PROCESS_TERMINATION_FAILED", "Process output handles remain open")
        cpu, peak, active = process.measurements()
        deadline = time.monotonic() + 5
        while active and time.monotonic() < deadline:
            time.sleep(0.01)
            cpu, peak, active = process.measurements()
        if active:
            raise BackendError("PROCESS_TERMINATION_FAILED", "Process tree remains active")
        output = directory_bytes(directory)
        if code is None:
            if log_count > limits.log_bytes or output > limits.output_bytes:
                code = "OUTPUT_LIMIT"
            elif exit_code == 1816:  # job user-time limit (ERROR_NOT_ENOUGH_QUOTA)
                code = "CPU_TIME_LIMIT"
            elif exit_code != 0 and peak >= limits.memory_mib * 1048576:
                code = "OUT_OF_MEMORY"
            elif exit_code != 0:
                code = "PROCESS_CRASH"
        return ProcessMeasurements(
            pid=process.pid,
            exit_code=exit_code,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            cpu_ms=cpu,
            peak_memory_bytes=peak,
            log_bytes=log_count,
            output_bytes=output,
            error_code=code,
        )
    except OSError:
        raise BackendError("OUTPUT_INVALID", "Cannot monitor private process output") from None
    finally:
        try:
            process.terminate_tree()
            for reader in readers:
                reader.join(timeout=5)
        finally:
            process.close()
