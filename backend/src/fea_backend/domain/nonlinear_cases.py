"""Nonlinear case definitions travel with the immutable workspace snapshot."""
import json
from collections.abc import Iterable
from typing import Any

from fea_backend.errors import BackendError


def nonlinear_static_cases(canonical: bytes) -> dict[str, Any]:
    values = json.loads(canonical)["model"].get("metadata", {}).get("nonlinear_static_cases", {})
    if not isinstance(values, dict):
        raise BackendError("SOURCE_SCHEMA_INVALID", "Invalid nonlinear static case definitions")
    return values


def require_linear_case(canonical: bytes, case_ids: Iterable[str]) -> None:
    definitions = nonlinear_static_cases(canonical)
    if any(case_id in definitions for case_id in case_ids):
        raise BackendError(
            "NONLINEAR_CASE_REQUIRES_TYPED_JOB",
            "Run the saved nonlinear load case using its nonlinear analysis workflow",
        )
