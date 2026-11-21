"""Bound the JSON request envelope before transport deserialization (including chunked input)."""

import json

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fea_backend.errors import BackendError


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    value: dict[str, object] = {}
    for key, item in pairs:
        if key in value:
            raise BackendError("DUPLICATE_JSON_KEY", "Duplicate JSON key")
        value[key] = item
    return value


def finite_constant(value: str) -> None:
    raise BackendError("NONFINITE_VALUE", "JSON numbers must be finite")


class RequestBodyLimit:
    def __init__(self, app: ASGIApp, max_bytes: int = 12_582_912) -> None:
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > self.max_bytes:
                response = JSONResponse(
                    {
                        "code": "INPUT_TOO_LARGE",
                        "message": "Request exceeds byte limit",
                        "trace_id": scope.get("state", {}).get("trace_id", ""),
                        "retryable": False,
                        "issues": [],
                    },
                    status_code=413,
                )
                await response(scope, receive, send)
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        content_type = next(
            (
                v.decode("latin1").lower().split(";")[0]
                for k, v in scope.get("headers", [])
                if k.lower() == b"content-type"
            ),
            "",
        )
        if body and (
            not content_type or content_type == "application/json" or content_type.endswith("+json")
        ):
            try:
                json.loads(body, object_pairs_hook=unique_object, parse_constant=finite_constant)
            except (ValueError, UnicodeError, RecursionError, BackendError) as exc:
                code = exc.code if isinstance(exc, BackendError) else "JSON_INVALID"
                await JSONResponse(
                    {
                        "code": code,
                        "message": "Invalid JSON request envelope",
                        "trace_id": scope.get("state", {}).get("trace_id", ""),
                        "retryable": False,
                        "issues": [],
                    },
                    status_code=400,
                )(scope, receive, send)
                return
        delivered = False

        async def replay() -> Message:
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)
