"""One notification wakes a bounded parent worker for an authorized serial run."""

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
from threading import Event
from uuid import UUID

from fea_backend.application.analysis_plans.service import AnalysisPlanService
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.service import JobService
from fea_backend.application.security.service import AuthorizationService
from fea_backend.config import Settings
from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.factory import artifact_store
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.results import PostgresResultPublisher
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.infrastructure.identity.store import PostgresIdentityStore
from fea_backend.solvers.registry import production_registry
from fea_backend.telemetry import log_context, worker_stage
from fea_backend.workers.cloud.database import CloudQueue, CloudUnitOfWork
from fea_backend.workers.cloud.messages import QueueDelivery
from fea_backend.workers.cloud.policy import bounded_request, require_cloud_execution
from fea_backend.workers.cloud.sandbox import SandboxExecutor
from fea_backend.workers.runner.worker import Worker
from fea_backend.infrastructure.db.pdelta import PostgresPDeltaPublisher
from fea_backend.workers.runner.pdelta_task import PDeltaRunner

# Within the existing 120-second subscriber limit, reserve 30 seconds for the
# task lease, 20 for Sandbox cleanup and 15 for startup, dispatch and ACK.
INLINE_START_WINDOW_SECONDS = 55


@contextmanager
def parent_worker(settings: Settings) -> Iterator[tuple[Worker, CloudQueue]]:
    require_cloud_execution(settings)
    if (
        settings.execution_mode != "vercel"
        or not settings.cloud_analysis_enabled
        or not settings.database_url
        or not settings.worker_database_url
        or not settings.cloud_snapshot_id
    ):
        raise BackendError("CLOUD_ANALYSIS_PAUSED", "Cloud execution is disabled")
    app = make_engine(settings.database_url.get_secret_value(), pool_size=1, max_overflow=0)
    queue_engine = make_engine(
        settings.worker_database_url.get_secret_value(), pool_size=1, max_overflow=0
    )
    try:
        auth = AuthorizationService(PostgresIdentityStore(app))

        def work(scope: ProjectScope) -> PostgresUnitOfWork:
            return CloudUnitOfWork(app, scope)

        plans = AnalysisPlanService(
            auth,
            work,
            production_registry(settings.solver_allowlist, offline_receipt=True),
            lambda _: ResourceLimits(
                wall_time_seconds=30, memory_mib=512, max_dofs=settings.analysis_max_dofs
            ),
            request_policy=bounded_request,
        )
        jobs = JobService(auth, work, plans, settings.queue_policy)
        queue = CloudQueue(queue_engine, settings.queue_policy)
        from fea_backend.infrastructure.db.free_tier import FreeTierGuard

        store = artifact_store(settings, resource_guard=FreeTierGuard(app))
        artifacts = ArtifactService(
            auth, work, lambda: store, max_bytes=settings.artifact_max_bytes
        )
        from fea_backend.application.analysis_plans.mesh_inputs import MeshInputs

        plans.mesh_inputs = MeshInputs(artifacts)
        with tempfile.TemporaryDirectory(prefix="fea-cloud-parent-") as temporary:
            executor = SandboxExecutor(
                settings.cloud_snapshot_id, settings=settings, reserve=queue.reserve_runtime_sandbox
            )
            stop = Event()
            directory = Path(temporary)
            yield (
                Worker(
                    queue,
                    jobs,
                    artifacts,
                    PostgresResultPublisher(queue),
                    directory,
                    heartbeat_seconds=2,
                    shutdown=stop,
                    blas_threads=1,
                    output_bytes=1048576,
                    numerical_executor=executor,
                    parallel_artifacts=True,
                    pdelta_runner=PDeltaRunner(
                        queue, jobs, artifacts, PostgresPDeltaPublisher(queue), directory, stop,
                        executor=executor.pdelta, output_bytes=1048576,
                    ),
                ),
                queue,
            )
    finally:
        queue_engine.dispose()
        app.dispose()


def next_run_task(
    worker: Worker, queue: CloudQueue, run: UUID, identity: AuthenticatedIdentity, project: UUID
) -> AnalysisJob | None:
    from fea_backend.application.jobs.runs import RunService

    service = RunService(worker.jobs)
    try:
        return service.advance(identity, project, run)
    except BackendError as exc:
        # Admission errors are persisted by RunService. Explicit resume reuses the same key.
        # Authorization expiry also leaves the existing tasks and quotas intact.
        queue.pause_run(run, exc.code)
        return None


def execute_task(
    worker: Worker,
    queue: CloudQueue,
    settings: Settings,
    job_id: UUID,
    generation: int,
    *,
    delivery: QueueDelivery | None = None,
    released_at: float | None = None,
) -> float | None:
    queue.reap(limit=1, job_ids=(job_id,))
    try:
        if not queue.admit_consumer(job_id, generation, settings.cloud_snapshot_id or ""):
            return None
    except BackendError as exc:
        if exc.code == "CLOUD_RESOURCE_QUOTA_EXHAUSTED":
            queue.fail_waiting(job_id, exc.code)
            return None
        raise
    try:
        with log_context(job_id=str(job_id)), worker_stage("claim"):
            lease = queue.claim_notified(
                worker.worker_id, worker.jobs.check_execution, job_id, generation
            )
    except BackendError as exc:
        if exc.code == "CLOUD_NOTIFICATION_STALE":
            return None
        raise
    if lease is None:
        if queue.retry_needed(job_id, generation):
            raise BackendError("CLOUD_BUSY", "Job is not available yet")
        return None
    handoff_ms = (perf_counter() - released_at) * 1000 if released_at is not None else None
    executor = worker.numerical_executor
    if isinstance(executor, SandboxExecutor):
        # Reusing the parent must never reuse the prior attempt's cleanup confirmation.
        executor.cleanup_confirmed = True
    try:
        worker.run_claimed(
            lease,
            queue_timing=delivery.claimed() if delivery else None,
            handoff_ms=handoff_ms,
        )
    finally:
        cleaned = isinstance(executor, SandboxExecutor) and executor.cleanup_confirmed
        if cleaned:
            queue.release_sandbox(lease)
    return perf_counter() if cleaned else None


def consume(
    settings: Settings, job_id: UUID, generation: int, delivery: QueueDelivery | None = None
) -> None:
    from fea_backend.workers.cloud.dispatch import deliver

    began = delivery.received_tick if delivery else perf_counter()
    with parent_worker(settings) as (worker, queue):
        if delivery and delivery.delivery_count > 1:
            queue.recover_run_tail(job_id)
        finished = queue.completed_run(job_id)
        released_at = None
        if finished is None:
            released_at = execute_task(worker, queue, settings, job_id, generation, delivery=delivery)
            if released_at is None:
                return
            finished = queue.completed_run(job_id)

        # The original lease stays open during the run. A redelivery reads the durable tail.
        for _ in range(4):
            if finished is None:
                return
            run, identity, project = finished
            job = next_run_task(worker, queue, run, identity, project)
            if job is None or job.state not in {"queued", "retry_wait"}:
                return
            if job.state == "retry_wait" or perf_counter() - began >= INLINE_START_WINDOW_SECONDS:
                # On an uncertain send, let the anchor retry instead of acknowledging it.
                deliver(worker.jobs, identity, job, settings, require_send=True)
                return
            released_at = execute_task(
                worker, queue, settings, job.job_id, 1, released_at=released_at
            )
            if released_at is None:
                return
            finished = queue.completed_run(job.job_id)
