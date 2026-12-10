"""Gemini Developer API transport for the Structural Agent."""

import json
import logging
import re
from http.client import HTTPException, HTTPSConnection
from typing import Any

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
        payload = {
            "systemInstruction": {"parts": [{"text": messages[0]["content"]}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": json.dumps(
                                {"available_tools": tools, "conversation": messages[1:]},
                                ensure_ascii=False,
                                allow_nan=False,
                            )
                        }
                    ],
                },
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
                "maxOutputTokens": max_output_tokens,
            },
        }
        conn = HTTPSConnection(HOST, timeout=timeout)
        try:
            conn.request(
                "POST",
                f"/v1beta/models/{self.model}:generateContent",
                json.dumps(payload),
                {"x-goog-api-key": self._key, "Content-Type": "application/json"},
            )
            response = conn.getresponse()
            if response.status != 200:
                logger.warning(
                    "Gemini upstream HTTP status=%d model=%s", response.status, self.model
                )
            if response.status in {400, 401, 403, 404}:
                raise BackendError("GEMINI_ACCESS_DENIED", "Gemini rejected the request")
            if response.status == 429:
                raise BackendError("GEMINI_RATE_LIMITED", "Gemini quota is temporarily unavailable")
            if response.status in {502, 503, 504} and response.getheader("Retry-After") is None:
                raise BackendError("GEMINI_UPSTREAM_TEMPORARY", "Gemini is temporarily unavailable")
            if response.status != 200:
                raise BackendError("GEMINI_UNAVAILABLE", "Gemini service is unavailable")
            raw = response.read(65_537)
        except TimeoutError:
            logger.warning("Gemini request timed out model=%s", self.model)
            raise BackendError("GEMINI_TIMEOUT", "Gemini request timed out") from None
        except (OSError, HTTPException) as exc:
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
            candidate = value["candidates"][0]
            if candidate["finishReason"] != "STOP":
                raise ValueError("incomplete response")
            parts = candidate["content"]["parts"]
            return "".join(
                part["text"] for part in parts if not part.get("thought") and "text" in part
            )
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            raise BackendError(
                "GEMINI_OUTPUT_INVALID", "Gemini returned an invalid response"
            ) from None
