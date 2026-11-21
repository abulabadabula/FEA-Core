"""Opaque bounded positions, bound to a scope/query; never an authorization credential."""

import base64
import json

from fea_backend.errors import BackendError


def encode_cursor(binding: str, position: str) -> str:
    return (
        base64.urlsafe_b64encode(json.dumps([1, binding, position], separators=(",", ":")).encode())
        .decode()
        .rstrip("=")
    )


def decode_cursor(value: str, binding: str) -> str:
    try:
        if not value or len(value) > 2048:
            raise ValueError
        data = json.loads(
            base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
        )
        if (
            not isinstance(data, list)
            or len(data) != 3
            or type(data[0]) is not int
            or data[0] != 1
            or data[1] != binding
            or not isinstance(data[2], str)
            or len(data[2]) > 256
        ):
            raise ValueError
        return data[2]
    except (ValueError, UnicodeError, RecursionError):
        raise BackendError("CURSOR_INVALID", "Cursor does not belong to this query") from None
