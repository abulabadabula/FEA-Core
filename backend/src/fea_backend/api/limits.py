"""Per-process bounded request/stream admissions; never an execution queue or auth store."""

import threading
from collections.abc import Callable
from uuid import UUID, uuid4

from starlette.responses import JSONResponse, StreamingResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fea_backend.errors import BackendError


class StreamSlot:
    def __init__(self, release: Callable[[], None]) -> None:
        self.release_callback, self.released = release, False
        self.lock = threading.Lock()

    def release(self) -> None:
        with self.lock:
            if not self.released:
                self.released = True
                self.release_callback()


class StreamGate:
    def __init__(self, maximum: int, per_identity: int) -> None:
        self.maximum, self.per_identity = maximum, per_identity
        self.lock = threading.Lock()
        self.active = 0
        self.owners: dict[UUID, int] = {}

    def acquire(self, principal: UUID) -> StreamSlot:
        with self.lock:
            count = self.owners.get(principal, 0)
            if self.active >= self.maximum or count >= self.per_identity:
                raise BackendError("STREAM_LIMIT_EXCEEDED", "Concurrent stream limit reached")
            self.active += 1
            self.owners[principal] = count + 1

        def release() -> None:
            with self.lock:
                self.active -= 1
                remaining = self.owners[principal] - 1
                if remaining:
                    self.owners[principal] = remaining
                else:
                    del self.owners[principal]

        return StreamSlot(release)


class LimitedStream(StreamingResponse):
    slot: StreamSlot
    close_callback: Callable[[], None] | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            try:
                if self.close_callback is not None:
                    self.close_callback()
            finally:
                self.slot.release()


class RequestAdmission:
    def __init__(self, app: ASGIApp, maximum: int) -> None:
        self.app, self.maximum = app, maximum
        self.active = 0
        self.lock = threading.Lock()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        trace = scope.get("state", {}).get("trace_id") or uuid4().hex
        scope.setdefault("state", {})["trace_id"] = trace

        async def traced(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [
                    *message.get("headers", []),
                    (b"x-request-id", trace.encode()),
                ]
                if not any(key.lower() == b"cache-control" for key, _ in message["headers"]):
                    message["headers"].append((b"cache-control", b"private, no-store"))
            await send(message)

        with self.lock:
            admitted = self.active < self.maximum
            if admitted:
                self.active += 1
        if not admitted:
            await JSONResponse(
                {
                    "code": "REQUEST_LIMIT_EXCEEDED",
                    "message": "Request limit reached",
                    "trace_id": trace,
                    "retryable": True,
                    "issues": [],
                },
                status_code=429,
                headers={"Retry-After": "5", "Cache-Control": "private, no-store"},
            )(scope, receive, traced)
            return
        try:
            await self.app(scope, receive, traced)
        finally:
            with self.lock:
                self.active -= 1
