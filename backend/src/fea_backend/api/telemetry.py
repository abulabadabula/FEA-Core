"""Observe ASGI completion (including SSE) without reading bodies, paths or headers."""

import os
from time import perf_counter
from uuid import uuid4

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fea_backend.telemetry import LOGGER, Metrics, log_context, log_event


class RequestTelemetry:
    def __init__(self, app: ASGIApp, metrics: Metrics) -> None:
        self.app, self.metrics = app, metrics
        self.function_region = os.environ.get("VERCEL_REGION")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        trace, started_at = uuid4().hex, perf_counter()
        state = scope.setdefault("state", {})
        state["trace_id"] = trace  # Never trust an inbound X-Request-ID/traceparent.
        status, started, completed = 500, False, False

        async def observed(message: Message) -> None:
            nonlocal status, started, completed
            if message["type"] == "http.response.start":
                status, started = message["status"], True
                headers = message.setdefault("headers", [])
                if not any(key.lower() == b"x-request-id" for key, _ in headers):
                    headers.append((b"x-request-id", trace.encode()))
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                completed = True
            await send(message)

        with log_context(trace_id=trace, phase="http"):
            try:
                await self.app(scope, receive, observed)
            except Exception:
                state["error_code"] = "INTERNAL_ERROR"
                if not started:
                    await JSONResponse(
                        {
                            "code": "INTERNAL_ERROR",
                            "message": "Request failed",
                            "trace_id": trace,
                            "retryable": False,
                            "issues": [],
                        },
                        status_code=500,
                        headers={"Cache-Control": "private, no-store"},
                    )(scope, receive, observed)
                elif not completed:
                    # HTTP status is already sent. Close the stream; log an aborted response.
                    await observed({"type": "http.response.body", "body": b""})
            finally:
                elapsed = (perf_counter() - started_at) * 1000
                aborted = not completed or (
                    status < 500 and state.get("error_code") == "INTERNAL_ERROR"
                )
                outcome = "aborted" if aborted else f"{status // 100}xx"
                route = getattr(scope.get("route"), "path", "other")
                self.metrics.observe(route, outcome, elapsed)
                log_event(
                    LOGGER,
                    "http_request",
                    status=status,
                    function_region=self.function_region,
                    elapsed_ms=elapsed,
                    error_code=state.get("error_code"),
                )
