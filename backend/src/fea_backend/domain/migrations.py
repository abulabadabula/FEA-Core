"""Explicit migration entry; never reinterpret unknown schema versions."""

from pydantic import JsonValue

from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.validation import reference_issues
from fea_backend.errors import BackendError


def load_canonical(value: dict[str, JsonValue]) -> CanonicalModel:
    if value.get("schema_version") != "fea-model/1.0":
        raise BackendError(
            "SCHEMA_VERSION_UNSUPPORTED", "No migration for this schema version", "/schema_version"
        )
    model = CanonicalModel.model_validate(value)
    issues = reference_issues(model)
    if issues:
        first = issues[0]
        raise BackendError(first.code, first.message, first.pointer)
    return model
