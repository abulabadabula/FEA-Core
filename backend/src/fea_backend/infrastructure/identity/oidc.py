"""Strict JWT/JWKS verification; no tenant/principal claims are trusted as DB identity."""

import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urlsplit
from uuid import UUID

import jwt

from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError


class IdentityBindings(Protocol):
    def resolve(self, issuer: str, subject: str) -> tuple[UUID, UUID] | None: ...


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: Any, msg: Any, headers: Any, newurl: Any
    ) -> None:
        return None


def fetch_jwks(url: str) -> dict[str, Any]:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.fragment:
        raise BackendError("CONFIG_IDENTITY", "Trusted HTTPS JWKS URL required")
    try:
        with urllib.request.build_opener(NoRedirect()).open(url, timeout=5) as response:
            data = response.read(262145)
        if len(data) > 262144:
            raise ValueError("Oversized JWKS")
        value = json.loads(data)
        if not isinstance(value, dict):
            raise ValueError("Invalid JWKS")
        return value
    except (OSError, ValueError):
        raise BackendError("IDENTITY_UNAVAILABLE", "Identity keys are unavailable") from None


class OIDCProvider:
    def __init__(
        self,
        issuer: str,
        audience: str,
        jwks_url: str,
        bindings: IdentityBindings,
        *,
        fetch: Callable[[str], dict[str, Any]] = fetch_jwks,
        cache_seconds: int = 300,
    ) -> None:
        for value in (issuer, jwks_url):
            parsed = urlsplit(value)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.fragment
            ):
                raise BackendError("CONFIG_IDENTITY", "Trusted HTTPS identity URLs required")
        if not audience or not 1 <= cache_seconds <= 3600:
            raise BackendError("CONFIG_IDENTITY", "Audience and bounded key cache required")
        self.issuer, self.audience, self.jwks_url = issuer, audience, jwks_url
        self.bindings, self.fetch, self.cache_seconds = bindings, fetch, cache_seconds
        self._keys: dict[str, jwt.PyJWK] = {}
        self._refreshed = -float("inf")
        self._lock = threading.Lock()

    def _refresh(self, *, forced: bool = False) -> None:
        now = time.monotonic()
        if not forced and self._keys and now - self._refreshed < self.cache_seconds:
            return
        # Unknown-kid/signature attacks cannot cause one network request per JWT.
        if forced and now - self._refreshed < 1:
            return
        value = self.fetch(self.jwks_url)
        rows = value.get("keys")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 32:
            raise BackendError("IDENTITY_UNAVAILABLE", "Invalid identity key set")
        keys: dict[str, jwt.PyJWK] = {}
        try:
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("Invalid key entry")
                if row.get("use", "sig") != "sig" or row.get("kty") not in {"RSA", "EC"}:
                    continue
                if row.get("alg") not in {"RS256", "ES256"}:
                    continue
                if row.get("alg") == "ES256" and row.get("crv") != "P-256":
                    raise ValueError("ES256 requires P-256")
                kid = row.get("kid")
                if not isinstance(kid, str) or not 1 <= len(kid) <= 128 or kid in keys:
                    raise ValueError("Invalid key identifier")
                key = jwt.PyJWK.from_dict(row)
                if key.algorithm_name == "RS256" and getattr(key.key, "key_size", 0) < 2048:
                    raise ValueError("RSA key too small")
                keys[kid] = key
        except (ValueError, TypeError, jwt.PyJWTError):
            raise BackendError("IDENTITY_UNAVAILABLE", "Invalid identity keys") from None
        if not keys:
            raise BackendError("IDENTITY_UNAVAILABLE", "No accepted identity keys")
        self._keys, self._refreshed = keys, now

    def authenticate(self, token: str) -> AuthenticatedIdentity:
        if not isinstance(token, str) or not 1 <= len(token) <= 16384:
            raise BackendError("AUTH_INVALID", "Authentication failed")
        try:
            header = jwt.get_unverified_header(token)
            kid, algorithm = header.get("kid"), header.get("alg")
            if (
                algorithm not in {"RS256", "ES256"}
                or not isinstance(kid, str)
                or len(kid) > 128
                or header.get("crit")
                or header.get("jku")
                or header.get("x5u")
            ):
                raise ValueError("Untrusted JWT header")
            with self._lock:
                self._refresh()
                for attempt in range(2):
                    key = self._keys.get(kid)
                    if key is None:
                        if attempt == 0:
                            self._refresh(forced=True)
                            continue
                        raise ValueError("Unknown key")
                    if key.algorithm_name != algorithm:
                        raise ValueError("Algorithm/key mismatch")
                    try:
                        claims = jwt.decode(
                            token,
                            key.key,
                            algorithms=[algorithm],
                            issuer=self.issuer,
                            audience=self.audience,
                            options={
                                "require": ["iss", "aud", "exp", "iat", "sub"],
                                "strict_aud": True,
                            },
                            leeway=0,
                        )
                        break
                    except jwt.InvalidSignatureError:
                        if attempt:
                            raise
                        self._refresh(forced=True)
                else:
                    raise ValueError("No verified key")
            if (
                type(claims["exp"]) not in (int, float)
                or type(claims["iat"]) not in (int, float)
                or claims["exp"] <= claims["iat"]
                or not isinstance(claims["sub"], str)
                or not 1 <= len(claims["sub"]) <= 255
            ):
                raise ValueError("Invalid claims")
            binding = self.bindings.resolve(self.issuer, claims["sub"])
            if binding is None:
                raise ValueError("Identity not provisioned")
            return AuthenticatedIdentity(
                principal_id=binding[0],
                identity_binding_id=binding[1],
                kind="oidc",
                expires_at=datetime.fromtimestamp(claims["exp"], UTC),
            )
        except (ValueError, TypeError, KeyError, OverflowError, jwt.PyJWTError):
            raise BackendError("AUTH_INVALID", "Authentication failed") from None
