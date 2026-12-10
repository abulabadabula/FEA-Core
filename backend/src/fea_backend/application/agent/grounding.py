"""Resolve provider references against locally retained, cited evidence."""

import re
from decimal import Decimal, InvalidOperation

from pydantic import JsonValue

REFERENCE = re.compile(r"\[\[([A-E])\.([A-Za-z0-9_.]+)\]\]")
NUMBER = re.compile(r"[+\-−]?(?:\d+(?:[.,]\d+)*|[.,]\d+)(?:[eE][+\-−]?\d+)?")
EvidenceValue = str | int | float


def evidence_paths(value: JsonValue, path: str = "") -> dict[str, EvidenceValue]:
    leaves: dict[str, EvidenceValue] = {}
    if isinstance(value, dict):
        for key, child in value.items():
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
                leaves.update(evidence_paths(child, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            leaves.update(evidence_paths(child, f"{path}.{index}"))
    elif isinstance(value, str | int | float) and not isinstance(value, bool):
        leaves[path.removeprefix(".")] = value
    return leaves


def grounded_text(text: str, references: dict[str, EvidenceValue], counts: set[Decimal]) -> str:
    def strip_number(match: re.Match[str]) -> str:
        try:
            if Decimal(match[0].replace("−", "-")) in counts:
                return match[0]
        except InvalidOperation:
            pass
        return "—"

    parts: list[str] = []
    position = 0
    for match in REFERENCE.finditer(text):
        parts.append(NUMBER.sub(strip_number, text[position : match.start()]))
        value = references.get(f"{match[1]}.{match[2]}")
        parts.append(str(value) if value is not None else "—")
        position = match.end()
    parts.append(NUMBER.sub(strip_number, text[position:]))
    return "".join(parts)
