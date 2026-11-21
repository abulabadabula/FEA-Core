"""Bounded SSE replay from committed events; one fresh auth/scope check each poll."""

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator
from functools import partial
from typing import Annotated
from uuid import UUID

from anyio import to_thread
from fastapi import APIRouter, Header, Query, Request

from fea_backend.api.jobs import Identity, Jobs
from fea_backend.api.limits import LimitedStream
from fea_backend.domain.jobs import TERMINAL
from fea_backend.errors import BackendError

router = APIRouter(prefix="/api/v1/projects/{project_id}/analysis-jobs")


def frame(event: str, data: object, sequence: int | None = None) -> bytes:
    prefix = f"id: {sequence}\n" if sequence is not None else ""
    return (
        prefix
        + f"event: {event}\ndata: "
        + json.dumps(data, separators=(",", ":"), allow_nan=False)
        + "\n\n"
    ).encode()


@router.get(
    "/{job_id}/events",
    response_class=LimitedStream,
    response_model=None,
    responses={
        200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}},
    },
)
async def stream_events(
    project_id: UUID,
    job_id: UUID,
    request: Request,
    identity: Identity,
    service: Jobs,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID", max_length=32)] = None,
    after: Annotated[int, Query(ge=0, le=9223372036854775807)] = 0,
    follow: bool = True,
) -> LimitedStream:
    if request.app.state.settings.execution_mode == "vercel":
        raise BackendError("CLOUD_STREAM_DISABLED", "Use bounded status polling")
    if last_event_id is not None:
        if (
            re.fullmatch(r"[0-9]{1,19}", last_event_id) is None
            or int(last_event_id) > 9223372036854775807
        ):
            raise BackendError("EVENT_CURSOR_INVALID", "Invalid event sequence")
        header_cursor = int(last_event_id)
        if after and after != header_cursor:
            raise BackendError("EVENT_CURSOR_INVALID", "Conflicting event cursors")
        after = header_cursor
    current = await to_thread.run_sync(service.get, identity, project_id, job_id)
    initial = await to_thread.run_sync(
        partial(service.events, identity, project_id, job_id, after=0, limit=1)
    )
    floor = initial[0].sequence - 1 if initial else 0
    reset = after > current.event_sequence or after < floor
    if reset:
        after = floor
    slot = request.app.state.stream_gate.acquire(identity.principal_id)
    config = request.app.state.settings

    async def stream() -> AsyncIterator[bytes]:
        nonlocal after
        started, heartbeat = time.monotonic(), time.monotonic()
        if reset:
            yield frame(
                "reset",
                {
                    "code": "EVENT_CURSOR_RESET",
                    "after": after,
                    "status_url": f"/api/v1/projects/{project_id}/analysis-jobs/{job_id}",
                },
                after,
            )
        while not await request.is_disconnected():
            try:
                values = await to_thread.run_sync(
                    partial(service.events, identity, project_id, job_id, after=after, limit=100)
                )
                current = await to_thread.run_sync(service.get, identity, project_id, job_id)
            except BackendError as exc:
                yield frame("error", {"code": exc.code})
                return
            for value in values:
                yield frame("job", value.model_dump(mode="json"), value.sequence)
                after = value.sequence
            if after >= current.event_sequence and (current.state in TERMINAL or not follow):
                yield frame("complete", {"after": after, "state": current.state})
                return
            now = time.monotonic()
            if now - started >= config.sse_max_seconds:
                yield frame("reconnect", {"after": after, "retry_ms": 1000})
                return
            if now - heartbeat >= config.sse_heartbeat_seconds:
                yield b": heartbeat\n\n"
                heartbeat = now
            if after < current.event_sequence:
                continue
            await asyncio.sleep(config.sse_poll_seconds)

    response = LimitedStream(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "private, no-store",
            "X-Accel-Buffering": "no",
            "Vary": "Authorization, Cookie, Origin",
            "X-Content-Type-Options": "nosniff",
        },
    )
    response.slot = slot
    return response
