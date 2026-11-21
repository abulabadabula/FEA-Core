"""Strict browser origin boundary, including loopback deployments."""

from urllib.parse import parse_qsl

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class OriginBoundary:
    def __init__(self, app: ASGIApp, allowed_origins: tuple[str, ...]) -> None:
        self.app, self.allowed = app, frozenset(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = {
                key.decode("latin1").lower(): value.decode("latin1")
                for key, value in scope.get("headers", [])
            }
            origin = headers.get("origin")
            cookie = "fea_session=" in headers.get("cookie", "")
            rejected = (
                origin is not None
                and origin not in self.allowed
                or headers.get("sec-fetch-site") == "cross-site"
                and origin not in self.allowed
                or cookie
                and origin is None
                and headers.get("sec-fetch-site") != "same-origin"
            )
            # Bearer credentials are never accepted from URLs, logs or SSE query strings.
            try:
                names = {
                    key.lower()
                    for key, _ in parse_qsl(
                        scope.get("query_string", b"").decode("utf-8"),
                        keep_blank_values=True,
                        max_num_fields=32,
                    )
                }
                rejected = rejected or bool(names & {"access_token", "token", "api_key"})
            except (ValueError, UnicodeError):
                rejected = True
            if rejected:
                await JSONResponse(
                    {
                        "code": "ORIGIN_REJECTED",
                        "message": "Request origin rejected",
                        "trace_id": scope.get("state", {}).get("trace_id", ""),
                        "retryable": False,
                        "issues": [],
                    },
                    status_code=403,
                )(scope, receive, send)
                return
        await self.app(scope, receive, send)
