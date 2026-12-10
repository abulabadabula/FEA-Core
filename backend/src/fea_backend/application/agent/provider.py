"""Provider protocol and the output schema for one reasoning step."""

from typing import Protocol

from pydantic import JsonValue

from fea_backend.application.agent.contracts import AgentAnswer


class LLMProvider(Protocol):
    def generate(
        self,
        messages: list[dict[str, JsonValue]],
        tools: list[dict[str, JsonValue]],
        schema: dict[str, JsonValue],
        *,
        timeout: float,
        max_output_tokens: int,
    ) -> str: ...


class RoutingProvider:
    """Use an explicitly configured reasoning model only once a tool has returned."""

    def __init__(self, primary: LLMProvider, reasoning: LLMProvider | None = None) -> None:
        self.primary = primary
        self.reasoning = reasoning

    def generate(
        self,
        messages: list[dict[str, JsonValue]],
        tools: list[dict[str, JsonValue]],
        schema: dict[str, JsonValue],
        *,
        timeout: float,
        max_output_tokens: int,
    ) -> str:
        selected = (
            self.reasoning
            if self.reasoning and any(message.get("role") == "tool" for message in messages)
            else self.primary
        )
        return selected.generate(
            messages, tools, schema, timeout=timeout, max_output_tokens=max_output_tokens
        )


def response_schema(tool_names: list[str]) -> dict[str, JsonValue]:
    final = AgentAnswer.model_json_schema()
    actions: list[JsonValue] = [final]
    if tool_names:
        names: list[JsonValue] = list(tool_names)
        # Arguments are validated against the selected registry entry in the orchestrator.
        actions.append(
            {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["call_tool"]},
                    "name": {"type": "string", "enum": names},
                    "args": {"type": "object", "additionalProperties": True},
                },
                "required": ["kind", "name", "args"],
                "additionalProperties": False,
            }
        )
    return {"type": "object", "anyOf": actions}
