import asyncio
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

pytest.importorskip("vercel.queue")

from fea_backend.errors import BackendError
from fea_backend.workers.cloud.messages import Notification
from vercel.queue import Message, MessageID, MessageMetadata, SanitizedName
from queues import native


def test_only_reviewed_private_cloud_subscriber_is_deployed():
    project = tomllib.loads((Path(__file__).resolve().parents[3] / "pyproject.toml").read_text())
    assert project["tool"]["vercel"]["subscribers"] == [{"entrypoint": "queues.native"}]


def test_embedded_sdk_typed_push_and_publish_deduplication(monkeypatch):
    import anyio
    from vercel.queue.embedded import embedded_queue_service

    calls = []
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
                while not calls:
                    await anyio.sleep(0.01)
            await anyio.sleep(0.1)

    asyncio.run(exercise())
    [(job_id, generation, timing)] = calls
    assert (job_id, generation) == (notification.job_id, 1)
    assert timing.delivery_count == 1
    assert timing.created_to_received_ms is not None
    assert timing.received_to_claim_ms >= 0


def delivery():
    return Message(
        payload=Notification(job_id=uuid4(), generation=1),
        metadata=MessageMetadata(
            message_id=MessageID("local-message"),
            topic="fea-core-native-free-v1",
            consumer_group=SanitizedName("fea-core-native-free-worker-v1"),
            created_at=datetime.now(UTC),
            delivery_count=2,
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
