"""At most 1 MiB of object bytes shared within one HTTP request, never across users."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from starlette.types import ASGIApp, Receive, Scope, Send

reads: ContextVar[dict[tuple[str, str], bytes] | None] = ContextVar(
    "artifact_request_reads", default=None
)


@contextmanager
def artifact_read_scope() -> Iterator[None]:
    token = reads.set({})
    try:
        yield
    finally:
        reads.reset(token)


class ArtifactReadScope:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        with artifact_read_scope():
            await self.app(scope, receive, send)
