"""The platform builds this declared subscriber into a private push function."""

from datetime import UTC, datetime
from time import perf_counter

import anyio
from pydantic import ValidationError
from vercel.queue import Message, RetryAfter, Topic, subscribe

from fea_backend.config import Settings
from fea_backend.errors import BackendError
from fea_backend.telemetry import configure_logging
from fea_backend.workers.cloud.messages import TOPIC, Notification, QueueDelivery
from fea_backend.workers.cloud.runtime import consume

notifications = Topic[Notification](TOPIC)


@subscribe(
    topic=notifications,
    consumer_group="fea-core-native-free-worker-v1",
    retry_after=15,
    max_concurrency=1,
    max_attempts=4,
)
async def solve(message: Message[Notification]) -> None:
    received_tick = perf_counter()
    delivery = QueueDelivery(
        created_at=message.metadata.created_at,
        received_at=datetime.now(UTC),
        received_tick=received_tick,
        delivery_count=message.metadata.delivery_count,
    )
    notification = message.payload
    configure_logging()
    try:
        await anyio.to_thread.run_sync(
            consume, Settings(), notification.job_id, notification.generation, delivery
        )
    except BackendError as exc:
        # Permanent policy/quota/stale errors are acknowledged, never retried forever.
        if exc.code in {
            "CLOUD_ANALYSIS_PAUSED",
            "CLOUD_PLAN_UNSUPPORTED",
            "CLOUD_ALLOCATION_DENIED",
            "CLOUD_RESOURCE_QUOTA_EXHAUSTED",
            "CLOUD_NOTIFICATION_STALE",
            "CLOUD_PROFILE_MISMATCH",
        }:
            return
        # No raw provider response, SQL, token or task input enters queue error logs.
        raise RetryAfter(15, reason=exc.code) from None
    except ValidationError:
        raise RetryAfter(60, reason="CONFIG_INVALID") from None
    except Exception:
        raise RetryAfter(15, reason="CLOUD_CONSUMER_UNAVAILABLE") from None
