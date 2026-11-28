"""One notification owns one short-lived parent worker; never a polling loop."""

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from fea_backend.application.analysis_plans.service import AnalysisPlanService
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.service import JobService
from fea_backend.application.security.service import AuthorizationService
from fea_backend.config import Settings
from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.planning import ResourceLimits
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.factory import artifact_store
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.results import PostgresResultPublisher
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.infrastructure.identity.store import PostgresIdentityStore
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.cloud.database import CloudQueue, CloudUnitOfWork
from fea_backend.workers.cloud.messages import QueueDelivery
from fea_backend.workers.cloud.policy import bounded_request, require_cloud_execution
from fea_backend.workers.cloud.sandbox import SandboxExecutor
from fea_backend.workers.runner.worker import Worker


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
            yield (
                Worker(
                    queue,
                    jobs,
                    artifacts,
                    PostgresResultPublisher(queue),
                    Path(temporary),
                    heartbeat_seconds=2,
                    blas_threads=1,
                    output_bytes=1048576,
                    numerical_executor=SandboxExecutor(
                        settings.cloud_snapshot_id,
                        settings=settings,
                        reserve=queue.reserve_runtime_sandbox,
                    ),
                ),
                queue,
            )
    finally:
        queue_engine.dispose()
        app.dispose()


def continue_run(worker: Worker, queue: CloudQueue, settings: Settings, job_id: UUID) -> bool:
    from fea_backend.application.jobs.runs import RunService
    from fea_backend.workers.cloud.dispatch import notify

    finished = queue.completed_run(job_id)
    if finished is None:
        return False
    run, identity, project = finished
    service = RunService(worker.jobs)
    try:
        job = service.advance(identity, project, run)
        if job is not None and job.state in {"queued", "retry_wait"}:
            notify(worker.jobs, identity, job, settings)
    except BackendError as exc:
        # Admission errors are persisted by RunService. Explicit resume reuses the same key.
        # Authorization expiry also leaves the existing tasks and quotas intact.
        queue.pause_run(run, exc.code)
    return True


def consume(
    settings: Settings, job_id: UUID, generation: int, delivery: QueueDelivery | None = None
) -> None:
    with parent_worker(settings) as (worker, queue):
        # A duplicate completion notification can recover a crash between publication and handoff.
        if continue_run(worker, queue, settings, job_id):
            return
        queue.reap(limit=1, job_ids=(job_id,))
        try:
            if not queue.admit_consumer(job_id, generation, settings.cloud_snapshot_id or ""):
                return
        except BackendError as exc:
            if exc.code == "CLOUD_RESOURCE_QUOTA_EXHAUSTED":
                queue.fail_waiting(job_id, exc.code)
                return
            raise
        try:
            lease = queue.claim_notified(
                worker.worker_id, worker.jobs.check_execution, job_id, generation
            )
        except BackendError as exc:
            if exc.code == "CLOUD_NOTIFICATION_STALE":
                return
            raise
        if lease is None:
            if queue.retry_needed(job_id, generation):
                raise BackendError("CLOUD_BUSY", "Job is not available yet")
            return
        try:
            worker.run_claimed(lease, queue_timing=delivery.claimed() if delivery else None)
        finally:
            executor = worker.numerical_executor
            if isinstance(executor, SandboxExecutor) and executor.cleanup_confirmed:
                queue.release_sandbox(lease)
        continue_run(worker, queue, settings, job_id)
