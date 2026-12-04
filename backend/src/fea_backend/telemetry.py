"""Allowlisted structured context. Never serialize arbitrary request/config objects."""

import json
import logging
import math
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock
from time import perf_counter
from typing import Any

CONTEXT: ContextVar[dict[str, object] | None] = ContextVar("fea_log_context", default=None)
LOGGER = logging.getLogger("fea_backend")
EVENTS = frozenset(
    {
        "http_request",
        "job_submitted",
        "job_failed",
        "worker_started",
        "worker_phase",
        "worker_completed",
        "worker_failed",
        "worker_interrupted",
        "worker_measurements",
        "metrics_snapshot",
    }
)
PHASES = frozenset(
    {
        "http",
        "loading",
        "validating",
        "meshing",
        "assembling",
        "solving",
        "postprocessing",
        "publishing",
        "settling",
    }
)
WORKER_STAGES = frozenset({
    "claim", "sandbox_start", "input_upload", "sandbox_command", "output_download",
    "sandbox_cleanup", "artifact_auth",
    "artifact_reserve", "artifact_upload", "artifact_complete", "artifact_verify_record",
    "artifact_verify_content", "result_publish",
})
ARTIFACT_KINDS = frozenset({"diagnostic", "result_field", "result_manifest"})
ENGINES = frozenset({"native-2d", "pynite-3d", "native-plane-2d", "native-modal-3d", "none"})
ID = re.compile(r"(?:[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|job:[0-9]+)\Z")


def configure_logging() -> None:
    """Only product events on stderr. Do not enable SQL/HTTP access or root logging."""
    if not LOGGER.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(message)s"))
        LOGGER.addHandler(handler)
    LOGGER.setLevel(logging.INFO)
    LOGGER.propagate = False


@contextmanager
def log_context(**values: object) -> Iterator[None]:
    token = CONTEXT.set({**(CONTEXT.get() or {}), **values})
    try:
        yield
    finally:
        CONTEXT.reset(token)


def set_phase(phase: str) -> None:
    if phase in PHASES:
        CONTEXT.set({**(CONTEXT.get() or {}), "phase": phase})


def log_event(logger: logging.Logger, event: str, **context: object) -> None:
    if event not in EVENTS:
        return
    fields: dict[str, object] = {}
    for key, value in {**(CONTEXT.get() or {}), **context}.items():
        if key in {"trace_id", "job_id", "attempt_id", "result_id"}:
            if isinstance(value, str) and ID.fullmatch(value):
                fields[key] = value
        elif key == "stage" and isinstance(value, str) and value in WORKER_STAGES:
            fields[key] = value
        elif key == "artifact_kind" and isinstance(value, str) and value in ARTIFACT_KINDS:
            fields[key] = value
        elif key == "function_region" and isinstance(value, str):
            if re.fullmatch(r"[a-z]{3}[0-9]{1,2}", value):
                fields[key] = value
        elif key == "phase" and isinstance(value, str) and value in PHASES:
            fields[key] = value
        elif key == "engine" and isinstance(value, str) and value in ENGINES:
            fields[key] = value
        elif key == "error_code" and isinstance(value, str):
            if re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", value):
                fields[key] = value
        elif key in {"elapsed_ms", "queue_wait_ms", "cpu_ms", "peak_memory_bytes", "output_bytes"}:
            if isinstance(value, (int, float)) and math.isfinite(value) and 0 <= value <= 1e18:
                fields[key] = value
        elif key == "status" and isinstance(value, int) and 100 <= value <= 599:
            fields[key] = value
    try:
        logger.info(json.dumps({"event": event, **fields}, allow_nan=False))
    except (OSError, ValueError):
        # Observability must not turn a committed result into a failed attempt.
        return


@contextmanager
def worker_stage(
    stage: str, *, timings: dict[str, float] | None = None, artifact_kind: str | None = None
) -> Iterator[None]:
    started = perf_counter()
    try:
        yield
    finally:
        elapsed_ms = (perf_counter() - started) * 1000
        if timings is not None:
            timings[stage] = elapsed_ms
        if (CONTEXT.get() or {}).get("job_id"):
            log_event(LOGGER, "worker_phase", stage=stage, artifact_kind=artifact_kind,
                      elapsed_ms=round(elapsed_ms, 3))


class Metrics:
    """Bounded process-local histograms. No identity, path, model or job labels."""

    BOUNDS = (10, 100, 1000, 10000, 60000, 600000)
    OUTCOMES = frozenset({"1xx", "2xx", "3xx", "4xx", "5xx", "aborted", "success", "failed"})

    def __init__(self, operations: tuple[str, ...]) -> None:
        self.operations = frozenset(operations)
        self.lock = Lock()
        self.series: dict[tuple[str, str, str], dict[str, Any]] = {}

    def observe(
        self, operation: str, outcome: str, elapsed_ms: float, *, engine: str = "none"
    ) -> None:
        if not math.isfinite(elapsed_ms) or elapsed_ms < 0:
            return
        key = (
            operation if operation in self.operations else "other",
            outcome if outcome in self.OUTCOMES else "failed",
            engine if engine in ENGINES else "none",
        )
        with self.lock:
            if key not in self.series and len(self.series) >= 2047:
                key = ("other", "failed", "none")
            value = self.series.setdefault(
                key, {"count": 0, "sum_ms": 0.0, "max_ms": 0.0, "buckets": [0] * 7}
            )
            value["count"] += 1
            value["sum_ms"] += elapsed_ms
            value["max_ms"] = max(value["max_ms"], elapsed_ms)
            index = next((i for i, bound in enumerate(self.BOUNDS) if elapsed_ms <= bound), 6)
            value["buckets"][index] += 1

    def snapshot(self) -> dict[str, object]:
        with self.lock:
            return {
                "bounds_ms": self.BOUNDS,
                "series": [
                    {
                        "operation": key[0],
                        "outcome": key[1],
                        "engine": key[2],
                        **value,
                        "buckets": list(value["buckets"]),
                    }
                    for key, value in sorted(self.series.items())
                ],
            }

    def emit(self) -> None:
        try:
            LOGGER.info(json.dumps({"event": "metrics_snapshot", **self.snapshot()}))
        except (OSError, ValueError):
            return
