"""The platform builds this declared subscriber into a private push function."""

import json
import logging
import os
import re
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from urllib.parse import urlsplit

import anyio
from pydantic import ValidationError
from vercel.queue import Message, RetryAfter, Topic, subscribe

from fea_backend.config import Settings
from fea_backend.errors import BackendError
from fea_backend.telemetry import LOGGER, configure_logging
from fea_backend.workers.cloud.database import CloudClaimContention, CloudSandboxHeld
from fea_backend.workers.cloud.messages import TOPIC, Notification, QueueDelivery
from fea_backend.workers.cloud.runtime import consume

CONSUMER_GROUP = "fea-core-native-free-worker-v1"
notifications = Topic[Notification](TOPIC)
_ACK_PATH = f"/api/v3/topic/{TOPIC}/consumer/{CONSUMER_GROUP}/lease/"
_MESSAGE_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")


@dataclass(frozen=True)
class _PendingAck:
    message_id: str
    job_id: str
    returning_tick: float


_pending_ack: ContextVar[_PendingAck | None] = ContextVar("pending_queue_ack", default=None)


def _emit_queue_timing(event: str, pending: _PendingAck, at: datetime, **fields: object) -> None:
    try:
        LOGGER.info(json.dumps({
            "event": event,
            "at": at.isoformat(),
            "message_id": pending.message_id,
            "job_id": pending.job_id,
            **fields,
        }, allow_nan=False))
    except (OSError, ValueError):
        # A timing observation must never change delivery or retry behavior.
        return


class _AckResponseHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        pending = _pending_ack.get()
        if pending is None or record.levelno != logging.INFO:
            return
        try:
            event = json.loads(record.getMessage())
            if (
                not isinstance(event, dict)
                or event.get("event") != "http.response"
                or event.get("method") != "DELETE"
                or event.get("status_code") != 204
                or not isinstance(event.get("url"), str)
                or not urlsplit(event["url"]).path.startswith(_ACK_PATH)
            ):
                return
            at = datetime.fromtimestamp(record.created, UTC)
        except (ValueError, OSError, OverflowError):
            return
        _pending_ack.set(None)
        _emit_queue_timing(
            "queue_ack_confirmed", pending, at,
            return_to_ack_ms=round((perf_counter() - pending.returning_tick) * 1000, 3),
        )


_ack_handler = _AckResponseHandler()


def _configure_ack_logging() -> None:
    # vercel-queue 0.11.2 emits its HTTP response event after receiving the reply.
    # Keep its debug records private to this filter and leave root logging alone.
    sdk_logger = logging.getLogger("vercel.queue")
    sdk_logger.handlers[:] = [_ack_handler]
    sdk_logger.propagate = False
    sdk_logger.setLevel(logging.INFO)
    os.environ["VERCEL_QUEUE_DEBUG"] = "1"


@subscribe(
    topic=notifications,
    consumer_group=CONSUMER_GROUP,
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
    _pending_ack.set(None)
    _configure_ack_logging()
    try:
        await anyio.to_thread.run_sync(
            consume, Settings(), notification.job_id, notification.generation, delivery
        )
    except BackendError as exc:
        if isinstance(exc, CloudClaimContention):
            delays = (2, 4, 8)
            index = min(max(message.metadata.delivery_count - 1, 0), len(delays) - 1)
            raise RetryAfter(delays[index], reason=exc.code) from None
        if exc.code == "CLOUD_HANDOFF_HELD" or isinstance(exc, CloudSandboxHeld):
            # Preserve the original message beyond the durable 180-second orphan hold.
            raise RetryAfter(185, reason=exc.code) from None
        # Permanent policy/quota/stale errors are acknowledged, never retried forever.
        if exc.code not in {
            "CLOUD_ANALYSIS_PAUSED",
            "CLOUD_PLAN_UNSUPPORTED",
            "CLOUD_ALLOCATION_DENIED",
            "CLOUD_RESOURCE_QUOTA_EXHAUSTED",
            "CLOUD_NOTIFICATION_STALE",
            "CLOUD_PROFILE_MISMATCH",
        }:
            # No raw provider response, SQL, token or input enters queue error logs.
            raise RetryAfter(15, reason=exc.code) from None
    except ValidationError:
        raise RetryAfter(60, reason="CONFIG_INVALID") from None
    except Exception:
        raise RetryAfter(15, reason="CLOUD_CONSUMER_UNAVAILABLE") from None

    message_id = str(message.metadata.message_id)
    if _MESSAGE_ID.fullmatch(message_id):
        pending = _PendingAck(message_id, str(notification.job_id), perf_counter())
        _pending_ack.set(pending)
        _emit_queue_timing(
            "queue_subscriber_returning", pending, datetime.now(UTC),
            message_created_at=delivery.created_at.isoformat(),
            subscriber_received_at=delivery.received_at.isoformat(),
            delivery_count=delivery.delivery_count,
        )
