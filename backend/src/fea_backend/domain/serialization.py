"""fea-canonical-json/1: Python binary64 shortest representation, never rounding."""

import hashlib
import json
import math
from decimal import Decimal
from typing import cast

from pydantic import JsonValue

from fea_backend.domain.models import CanonicalModel, Contract
from fea_backend.errors import BackendError

UNORDERED_COLLECTIONS = frozenset(
    {
        "nodes",
        "materials",
        "sections",
        "elements",
        "constraints",
        "load_patterns",
        "loads",
        "load_cases",
        "load_combinations",
        "mass_sources",
        "functions",
        "groups",
    }
)


def normalize(value: JsonValue, key: str = "") -> JsonValue:
    if isinstance(value, float):
        if not math.isfinite(value):
            raise BackendError("NONFINITE_VALUE", "NaN/Infinity cannot be serialized")
        return 0.0 if value == 0 else value
    if isinstance(value, dict):
        return {k: normalize(v, k) for k, v in value.items()}
    if isinstance(value, list):
        rows = [normalize(v) for v in value]
        if key in UNORDERED_COLLECTIONS:
            rows.sort(key=lambda v: str(v["id"]) if isinstance(v, dict) else "")
        return rows
    return value


def canonical_bytes(model: CanonicalModel) -> bytes:
    # Metadata may contain nested extension objects; do not reorder their arrays as entities.
    data = cast(dict[str, JsonValue], model.model_dump(mode="json"))
    metadata = data.pop("metadata")
    normalized = cast(dict[str, JsonValue], normalize(data))
    normalized["metadata"] = normalize_metadata(metadata)
    return json.dumps(
        {"canonicalizer": "fea-canonical-json/1", "model": normalized},
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf-8")


def normalize_metadata(value: JsonValue) -> JsonValue:
    if isinstance(value, dict):
        return {k: normalize_metadata(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize_metadata(v) for v in value]
    return normalize(value)


def digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def json_numeric_equivalent(left: bytes, right: bytes) -> bool:
    """Exact JSON value comparison across JSONB's numeric spelling changes.

    Decimal parsing preserves arbitrary integer precision and distinguishes a
    changed value from exponent expansion; booleans remain distinct from numbers.
    Array order is significant. This does not replace frozen-byte checksums.
    """
    def equal(a, b):
        if type(a) is not type(b):
            return False
        if isinstance(a, dict):
            return a.keys() == b.keys() and all(equal(v, b[k]) for k, v in a.items())
        if isinstance(a, list):
            return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b, strict=True))
        return a == b
    return equal(json.loads(left, parse_float=Decimal, parse_int=Decimal),
                 json.loads(right, parse_float=Decimal, parse_int=Decimal))


def contract_hash(value: Contract) -> str:
    """Exact sorted JSON identity shared by numerical inputs and their receipts."""
    return digest(
        json.dumps(
            value.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    )


def content_hash(model: CanonicalModel) -> str:
    return digest(canonical_bytes(model))
