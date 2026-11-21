"""Heartbeat remains independent of compilation, numeric loops and artifact IO."""

import threading
from types import TracebackType
from typing import Self

from fea_backend.application.jobs.ports import ExecutionCheck, WorkerQueue
from fea_backend.domain.execution import ProgressEvent
from fea_backend.domain.jobs import JobLease, Phase
from fea_backend.errors import BackendError


class LeaseMonitor:
    def __init__(
        self,
        queue: WorkerQueue,
        lease: JobLease,
        check: ExecutionCheck,
        interval: float,
    ) -> None:
        self.queue, self.lease, self.check, self.interval = queue, lease, check, interval
        self.stop = threading.Event()
        self.cancel = threading.Event()
        self.lock = threading.Lock()
        self.phase: Phase = "loading"
        self.error: BackendError | None = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def progress(self, value: ProgressEvent) -> None:
        with self.lock:
            self.phase = value.phase

    def _run(self) -> None:
        while not self.stop.is_set():
            try:
                with self.lock:
                    phase = self.phase
                current = self.queue.heartbeat(self.lease.token, self.check, phase)
                if current.job.state == "cancel_requested":
                    self.cancel.set()
            except BackendError as exc:
                self.error = exc
                self.cancel.set()  # fail closed; a disconnected owner cannot publish
                return
            except Exception:
                self.error = BackendError("WORKER_MONITOR_FAILED", "Attempt monitor failed")
                self.cancel.set()
                return
            self.stop.wait(self.interval)

    def require_live(self) -> None:
        if self.error is not None:
            raise self.error
        if self.cancel.is_set():
            raise BackendError("CANCELLED", "Attempt cancellation requested")

    def __enter__(self) -> Self:
        self.thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.stop.set()
        self.thread.join(timeout=30)
        if self.thread.is_alive() and exc is None:
            raise BackendError("WORKER_MONITOR_FAILED", "Heartbeat did not stop within deadline")
