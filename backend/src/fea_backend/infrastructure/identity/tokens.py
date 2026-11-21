import hashlib
import re
import secrets

from fea_backend.errors import BackendError


def issue_token() -> str:
    return "fea_" + secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    if not re.fullmatch(r"fea_[A-Za-z0-9_-]{43}", token):
        raise BackendError("AUTH_INVALID", "Authentication failed")
    return hashlib.sha256(token.encode("ascii")).hexdigest()
