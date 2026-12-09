"""Gemini Developer API transport for the local, text-only pilot."""

import json
import re
from http.client import HTTPException, HTTPSConnection
from typing import Any

from pydantic import ValidationError

from fea_backend.application.agent.contracts import INTENT, AgentIntent
from fea_backend.errors import BackendError

DEFAULT_MODEL = "gemini-3.5-flash-lite"
HOST = "generativelanguage.googleapis.com"
SYSTEM = (
    "你是 FEA 结构设计助手。使用用户语言。"
    "查询截面名称、型号或分配时用 query_frame_sections。"
    "询问截面属性、properties、面积、惯性矩或扭转常数时用 query_frame_section_properties。"
    "定位用 locate_frames。上次查询的构件只以数量提供。"
    "如有上次构件，'their'、'those' 或‘它们’之类的追问用 scope=previous。"
    "明确指这次选区时用 scope=selection。两个列表各从 1 编号，省略 targets 表示整个列表。"
    "例如 'What are their properties?' 在上次有构件时用 query_frame_section_properties "
    "且 scope=previous；'What sections are selected?' 用 query_frame_sections 和 scope=selection。"
    "缺少必要目标时只问阻断操作的问题。不能编造工程值、访问附件、修改模型或提交求解。"
)
SCHEMA = {
    "type": "object",
    "anyOf": [
        {
            "properties": {"kind": {"type": "string", "enum": [kind]}, "text": {"type": "string"}},
            "required": ["kind", "text"],
            "additionalProperties": False,
        }
        for kind in ("answer", "ask")
    ]
    + [
        {
            "properties": {
                "kind": {"type": "string", "enum": ["call_tool"]},
                "name": {
                    "type": "string",
                    "enum": [
                        "query_frame_sections",
                        "query_frame_section_properties",
                        "locate_frames",
                    ],
                },
                "args": {
                    "type": "object",
                    "properties": {
                        "targets": {"type": "array", "items": {"type": "integer"}},
                        "scope": {"type": "string", "enum": ["selection", "previous"]},
                    },
                    "additionalProperties": False,
                },
            },
            "required": ["kind", "name", "args"],
            "additionalProperties": False,
        }
    ],
}


class Gemini:
    def __init__(self, key: str | None, model: str = DEFAULT_MODEL) -> None:
        self._key = key
        self.model = model

    def classify(
        self, prompt: str, workspace: str, count: int, previous_count: int = 0
    ) -> AgentIntent:
        if not self._key:
            raise BackendError("GEMINI_NOT_CONFIGURED", "Gemini key is not configured")
        if not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]{1,78}", self.model):
            raise BackendError("GEMINI_MODEL_INVALID", "Gemini model is invalid")
        # Project IDs, real object IDs, section names, attachments and tool values stay local.
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "prompt": prompt,
                                    "workspace": workspace,
                                    "selectedFrameCount": count,
                                    "previousFrameCount": previous_count,
                                },
                                ensure_ascii=False,
                            )
                        }
                    ],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": SCHEMA,
                "maxOutputTokens": 384,
            },
        }
        conn = HTTPSConnection(HOST, timeout=8)
        try:
            conn.request(
                "POST",
                f"/v1beta/models/{self.model}:generateContent",
                json.dumps(payload),
                {"x-goog-api-key": self._key, "Content-Type": "application/json"},
            )
            response = conn.getresponse()
            if response.status in {400, 401, 403, 404}:
                raise BackendError("GEMINI_ACCESS_DENIED", "Gemini rejected the request")
            if response.status == 429:
                raise BackendError("GEMINI_RATE_LIMITED", "Gemini quota is temporarily unavailable")
            if response.status != 200:
                raise BackendError("GEMINI_UNAVAILABLE", "Gemini service is unavailable")
            raw = response.read(65_537)
        except TimeoutError:
            raise BackendError("GEMINI_TIMEOUT", "Gemini request timed out") from None
        except (OSError, HTTPException):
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
            return INTENT.validate_json(
                "".join(
                    part["text"] for part in parts if not part.get("thought") and "text" in part
                )
            )
        except (ValidationError, ValueError, KeyError, TypeError, IndexError, AttributeError):
            raise BackendError(
                "GEMINI_OUTPUT_INVALID", "Gemini returned an invalid intent"
            ) from None
