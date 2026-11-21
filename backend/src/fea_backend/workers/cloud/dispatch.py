"""Bounded best-effort send after commit; durable compensation owns missed signals."""

import asyncio
from datetime import timedelta

from sqlalchemy import text

from fea_backend.config import Settings
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.telemetry import LOGGER, log_event
from fea_backend.workers.cloud.database import CloudQueue
from fea_backend.workers.cloud.messages import TOPIC, Notification
from fea_backend.workers.cloud.policy import require_cloud_execution


async def publish(notification: Notification, key: str) -> None:
    require_cloud_execution()
    import anyio
    from vercel.queue import Topic, send

    with anyio.fail_after(2):
        await send(
            Topic[Notification](TOPIC),
            notification,
            idempotency_key=key,
            retention=timedelta(minutes=15),
        )


def notify(job: AnalysisJob) -> None:
    if job.state not in {"queued", "retry_wait"} or job.attempt_count >= job.max_attempts:
        return
    signal = Notification(job_id=job.job_id, generation=job.attempt_count + 1)
    try:
        asyncio.run(publish(signal, f"submit-{signal.job_id}-{signal.generation}"))
    except Exception:
        # A failed or unknown send never changes the committed 202/Location contract.
        log_event(
            LOGGER, "job_submitted", job_id=str(job.job_id), error_code="CLOUD_DISPATCH_PENDING"
        )


def compensate(settings: Settings) -> dict[str, int]:
    require_cloud_execution()
    if settings.execution_mode != "vercel" or not settings.worker_database_url:
        raise BackendError("CLOUD_ANALYSIS_PAUSED", "Cloud compensation is not configured")
    engine = make_engine(
        settings.worker_database_url.get_secret_value(), pool_size=1, max_overflow=0
    )
    try:
        queue = CloudQueue(engine, settings.queue_policy)
        recovered = len(queue.recover())
        expired = queue.expire_undelivered()
        # Successful bounded recovery is the scheduler's database-clock observation.
        # Older installations lacking the optional observations migration still recover.
        with engine.begin() as connection:
            if connection.scalar(text("SELECT to_regprocedure('fea.cloud_note_compensation()')")):
                connection.execute(text("SELECT fea.cloud_note_compensation()"))
        sent = pending = 0
        if settings.cloud_analysis_enabled:
            for job_id, generation, round in queue.due():
                try:
                    asyncio.run(
                        publish(
                            Notification(job_id=job_id, generation=generation),
                            f"recovery-{job_id}-{generation}-{round}",
                        )
                    )
                    sent += 1
                except Exception:
                    pending += 1
        return {"recovered": recovered, "expired": expired, "sent": sent, "pending": pending}
    finally:
        engine.dispose()
