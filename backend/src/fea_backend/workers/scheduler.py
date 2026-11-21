from uuid import UUID

from fea_backend.application.jobs.ports import ExecutionCheck, WorkerQueue
from fea_backend.domain.jobs import JobLease


class Scheduler:
    """One bounded polling tick; M14 consumes the returned lease outside transactions."""

    def __init__(self, queue: WorkerQueue, check: ExecutionCheck, worker_id: UUID) -> None:
        self.queue, self.check, self.worker_id = queue, check, worker_id

    def tick(self) -> JobLease | None:
        self.queue.reap(limit=100)
        return self.queue.claim(self.worker_id, self.check)
