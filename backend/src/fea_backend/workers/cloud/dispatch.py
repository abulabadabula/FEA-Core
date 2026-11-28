"""Bounded best-effort send after commit; durable compensation owns missed signals."""

import asyncio
from datetime import timedelta

from fea_backend.application.jobs.service import JobService
from fea_backend.config import Settings
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.telemetry import LOGGER, log_event
from fea_backend.workers.cloud.database import CloudJobRepository, CloudQueue
from fea_backend.workers.cloud.messages import TOPIC, Notification
from fea_backend.workers.cloud.policy import require_cloud_execution


async def publish(
    notification: Notification, key: str, *, settings: Settings | None = None
) -> None:
    require_cloud_execution(settings)
    import anyio
    from vercel.queue import Topic, send

    with anyio.fail_after(2):
        await send(
            Topic[Notification](TOPIC),
            notification,
            idempotency_key=key,
            retention=timedelta(minutes=15),
        )


def deliver(
    service: JobService,
    identity: AuthenticatedIdentity,
    job: AnalysisJob,
    settings: Settings,
    *,
    recover: bool = False,
    require_send: bool = False,
) -> AnalysisJob:
    require_cloud_execution(settings)
    scope = service.authorization.revalidate(identity, job.project_id, "analysis:submit")[1]
    service.authorization.revalidate(identity, job.project_id, "model:read")
    if job.created_by != identity.principal_id:
        raise BackendError("ACTION_FORBIDDEN", "Only the submitting account may redeliver a job")
    if recover and settings.worker_database_url:
        engine = make_engine(
            settings.worker_database_url.get_secret_value(), pool_size=1, max_overflow=0
        )
        try:
            # Only this previously authorized job. Reaping preserves fencing and VM hold.
            CloudQueue(engine, settings.queue_policy).reap(limit=1, job_ids=(job.job_id,))
        finally:
            engine.dispose()
    with service.work(scope) as work:
        repository = work.jobs
        if not isinstance(repository, CloudJobRepository):
            raise BackendError("CLOUD_ANALYSIS_PAUSED", "Free cloud admission is unavailable")
        permit = repository.prepare_delivery(job.job_id)
        work.commit()
    if permit is not None:
        generation, round_number = permit
        try:
            asyncio.run(
                publish(
                    Notification(job_id=job.job_id, generation=generation),
                    f"free-{job.job_id}-{generation}-{round_number}",
                    settings=settings,
                )
            )
        except Exception:
            if require_send:
                raise BackendError(
                    "CLOUD_DISPATCH_PENDING", "The queue has not confirmed the run continuation"
                ) from None
            log_event(
                LOGGER, "job_submitted", job_id=str(job.job_id), error_code="CLOUD_DISPATCH_PENDING"
            )
    return service.get(identity, job.project_id, job.job_id)


def notify(
    service: JobService, identity: AuthenticatedIdentity, job: AnalysisJob, settings: Settings
) -> None:
    try:
        deliver(service, identity, job, settings)
    except Exception:
        # A failed/unknown send never changes the committed 202/Location contract.
        log_event(
            LOGGER, "job_submitted", job_id=str(job.job_id), error_code="CLOUD_DISPATCH_PENDING"
        )


def compensate(settings: Settings) -> dict[str, int]:
    require_cloud_execution(settings)
    raise BackendError(
        "CLOUD_ANALYSIS_PAUSED",
        "Use the authorized per-job delivery endpoint; global scheduling stays disabled",
    )
