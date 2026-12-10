"""Google's OpenAI-compatible Gemini transport for the Structural Agent."""

import json
import logging
import re
import time
from http.client import HTTPException, HTTPSConnection
from typing import Any
from uuid import uuid4

from pydantic import JsonValue

from fea_backend.errors import BackendError

DEFAULT_MODEL = "gemini-3.5-flash-lite"
HOST = "generativelanguage.googleapis.com"
logger = logging.getLogger(__name__)


class Gemini:
    def __init__(self, key: str | None, model: str = DEFAULT_MODEL) -> None:
        self._key = key
        self.model = model

    def generate(
        self,
        messages: list[dict[str, JsonValue]],
        tools: list[dict[str, JsonValue]],
        schema: dict[str, JsonValue],
        *,
        timeout: float,
        max_output_tokens: int,
    ) -> str:
        if not self._key:
            raise BackendError("GEMINI_NOT_CONFIGURED", "Gemini key is not configured")
        if not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]{1,78}", self.model):
            raise BackendError("GEMINI_MODEL_INVALID", "Gemini model is invalid")
        # The orchestrator checks the user's per-turn approval before invoking Gemini.
        # Its messages contain opted-in text, workspace counts and opaque evidence
        # placeholders. The actual model and result values are resolved locally.
        instructions = (
            f"{messages[0]['content']}\nReturn exactly one JSON object. For a tool call use "
            'kind "call_tool", name and args. Otherwise use kind "answer" or "ask", '
            "answer text, and optional evidence, assumptions, missing_inputs and suggestions."
        )
        payload = {
            "model": self.model,
            "reasoning_effort": "low",
            "max_tokens": max_output_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": instructions},
                {
                    "role": "user",
                    "content": json.dumps(
                        {"available_tools": tools, "conversation": messages[1:]},
                        ensure_ascii=False,
                        allow_nan=False,
                    ),
                },
            ],
        }
        conn = HTTPSConnection(HOST, timeout=timeout)
        call_id = uuid4().hex
        started = time.monotonic()

        def diagnostic(stage: str, **fields: str | int) -> None:
            # Vercel captures stdout even when the application logger filters INFO.
            print(
                json.dumps(
                    {
                        "event": "fea_gemini",
                        "stage": stage,
                        "call_id": call_id,
                        "model": self.model,
                        "endpoint": "google_openai_compatible",
                        "elapsed_ms": int((time.monotonic() - started) * 1000),
                        **fields,
                    }
                ),
                flush=True,
            )

        diagnostic("start", timeout_ms=int(timeout * 1000), max_tokens=max_output_tokens)
        phase = "connect"
        try:
            conn.connect()
            diagnostic("connected")
            phase = "send_request"
            conn.request(
                "POST",
                "/v1beta/openai/chat/completions",
                json.dumps(payload),
                {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"},
            )
            phase = "response_headers"
            diagnostic("request_sent")
            response = conn.getresponse()
            diagnostic("upstream_response", http_status=response.status)
            if response.status != 200:
                logger.warning(
                    "Gemini compatible API HTTP status=%d model=%s",
                    response.status,
                    self.model,
                )
            if response.status in {400, 401, 403, 404}:
                raise BackendError("GEMINI_ACCESS_DENIED", "Gemini rejected the request")
            if response.status == 429:
                raise BackendError("GEMINI_RATE_LIMITED", "Gemini quota is temporarily unavailable")
            if response.status in {502, 503, 504} and response.getheader("Retry-After") is None:
                raise BackendError("GEMINI_UPSTREAM_TEMPORARY", "Gemini is temporarily unavailable")
            if response.status != 200:
                raise BackendError("GEMINI_UNAVAILABLE", "Gemini service is unavailable")
            phase = "response_body"
            raw = response.read(65_537)
        except TimeoutError:
            diagnostic("timeout", phase=phase)
            logger.warning("Gemini request timed out model=%s", self.model)
            raise BackendError("GEMINI_TIMEOUT", "Gemini request timed out") from None
        except (OSError, HTTPException) as exc:
            diagnostic("transport_error", phase=phase, error_type=type(exc).__name__)
            logger.warning(
                "Gemini transport failed type=%s model=%s", type(exc).__name__, self.model
            )
            raise BackendError("GEMINI_UNAVAILABLE", "Gemini service is unavailable") from None
        finally:
            conn.close()
        try:
            if len(raw) > 65_536:
                raise ValueError("response size")
            value: Any = json.loads(raw)
            candidate = value["choices"][0]
            if candidate["finish_reason"] != "stop":
                raise ValueError("incomplete response")
            content = candidate["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("missing response")
            diagnostic("completion_received")
            return content
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            diagnostic("invalid_completion")
            raise BackendError(
                "GEMINI_OUTPUT_INVALID", "Gemini returned an invalid response"
            ) from None
