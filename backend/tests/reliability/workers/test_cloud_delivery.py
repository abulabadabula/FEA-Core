import asyncio
import json
import logging
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import pytest

pytest.importorskip("vercel.queue")

from fea_backend.errors import BackendError
from fea_backend.workers.cloud.messages import Notification
from vercel.queue import Message, MessageID, MessageMetadata, SanitizedName
from queues import native


@pytest.fixture(autouse=True)
def isolate_queue_logging(monkeypatch):
    logger = logging.getLogger("vercel.queue")
    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(logger, "level", logger.level)
    monkeypatch.setattr(logger, "propagate", logger.propagate)
    monkeypatch.delenv("VERCEL_QUEUE_DEBUG", raising=False)


def test_only_reviewed_private_cloud_subscriber_is_deployed():
    project = tomllib.loads((Path(__file__).resolve().parents[3] / "pyproject.toml").read_text())
    assert project["tool"]["vercel"]["subscribers"] == [{"entrypoint": "queues.native"}]


def test_embedded_sdk_typed_push_and_publish_deduplication(monkeypatch):
    import anyio
    from vercel.queue.embedded import embedded_queue_service

    calls, events = [], []
    monkeypatch.setattr(
        native, "_emit_queue_timing",
        lambda event, pending, at, **fields: events.append((event, pending, at, fields)),
    )
    notification = Notification(job_id=uuid4(), generation=1)
    monkeypatch.setattr(
        native, "consume", lambda settings, job_id, gen, delivery: calls.append(
            (job_id, gen, delivery.claimed())
        ),
    )

    async def exercise():
        async with embedded_queue_service() as service:
            client = service.get_async_client()
            for _ in range(2):
                await client.send(
                    native.notifications, notification, idempotency_key="same-notification"
                )
            with anyio.fail_after(5):
                while not calls or len(events) < 2:
                    await anyio.sleep(0.01)
            await anyio.sleep(0.1)

    asyncio.run(exercise())
    [(job_id, generation, timing)] = calls
    assert (job_id, generation) == (notification.job_id, 1)
    assert timing.delivery_count == 1
    assert timing.created_to_received_ms is not None
    assert timing.received_to_claim_ms >= 0
    returned, acknowledged = events
    assert returned[0] == "queue_subscriber_returning"
    assert acknowledged[0] == "queue_ack_confirmed"
    assert returned[1] == acknowledged[1]
    assert returned[1].job_id == str(notification.job_id)
    assert returned[3]["subscriber_received_at"]
    assert returned[2] <= acknowledged[2]
    assert acknowledged[3]["return_to_ack_ms"] >= 0


def test_unconfirmed_ack_does_not_emit_timing(monkeypatch):
    events = []
    monkeypatch.setattr(native, "_emit_queue_timing", lambda *args, **fields: events.append(args))
    pending = native._PendingAck("local-message", str(uuid4()), perf_counter())
    token = native._pending_ack.set(pending)
    try:
        for event in (
            {"event": "message.ack", "message_id": pending.message_id},
            {
                "event": "http.response", "method": "DELETE", "status_code": 404,
                "url": "http://127.0.0.1" + native._ACK_PATH + "redacted",
            },
            {
                "event": "http.response", "method": "DELETE", "status_code": 204,
                "url": "http://127.0.0.1/other",
            },
        ):
            native._ack_handler.emit(logging.LogRecord(
                "vercel.queue", logging.INFO, __file__, 0, json.dumps(event), (), None,
            ))
        assert events == []
    finally:
        native._pending_ack.reset(token)


def delivery(count=2):
    return Message(
        payload=Notification(job_id=uuid4(), generation=1),
        metadata=MessageMetadata(
            message_id=MessageID("local-message"),
            topic="fea-core-native-free-v1",
            consumer_group=SanitizedName("fea-core-native-free-worker-v1"),
            created_at=datetime.now(UTC),
            delivery_count=count,
        ),
    )


def test_retry_does_not_expose_provider_exception_text(monkeypatch):
    from vercel.queue import RetryAfter

    def unavailable(*args):
        raise BackendError("DB_UNAVAILABLE", "DO_NOT_LOG_DATABASE_PASSWORD")

    monkeypatch.setattr(native, "consume", unavailable)
    with pytest.raises(RetryAfter) as caught:
        asyncio.run(native.solve(delivery()))
    assert "DO_NOT_LOG" not in str(caught.value)
    assert "DB_UNAVAILABLE" in str(caught.value)


def test_unknown_failure_is_sanitized(monkeypatch):
    from vercel.queue import RetryAfter

    def unavailable(*args):
        raise RuntimeError("DO_NOT_LOG_PROVIDER_CREDENTIAL")

    monkeypatch.setattr(native, "consume", unavailable)
    with pytest.raises(RetryAfter) as caught:
        asyncio.run(native.solve(delivery()))
    assert "DO_NOT_LOG" not in str(caught.value)


@pytest.mark.parametrize("count, delay", [(1, 2), (2, 4), (3, 8)])
def test_claim_contention_uses_short_backoff(monkeypatch, count, delay):
    from vercel.queue import RetryAfter
    from fea_backend.workers.cloud.database import CloudClaimContention

    def occupied(*args):
        raise CloudClaimContention()

    monkeypatch.setattr(native, "consume", occupied)
    with pytest.raises(RetryAfter) as caught:
        asyncio.run(native.solve(delivery(count)))
    assert caught.value.timeout_seconds == delay


def test_sandbox_hold_outlives_short_backoff(monkeypatch):
    from vercel.queue import RetryAfter
    from fea_backend.workers.cloud.database import CloudSandboxHeld

    def held(*args):
        raise CloudSandboxHeld()

    monkeypatch.setattr(native, "consume", held)
    with pytest.raises(RetryAfter) as caught:
        asyncio.run(native.solve(delivery()))
    assert caught.value.timeout_seconds == 185
