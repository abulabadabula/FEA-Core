import secrets
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from fea_backend.application.security.service import IdentityProvider
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError

bearer = HTTPBearer(auto_error=False)


def current_identity(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> AuthenticatedIdentity:
    token = credentials.credentials if credentials else None
    cookie = request.cookies.get("fea_session")
    if cookie:
        if not request.app.state.settings.cookie_auth or token:
            raise BackendError("AUTH_INVALID", "Authentication failed")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            expected = request.cookies.get("fea_csrf", "")
            provided = request.headers.get("x-csrf-token", "")
            if not expected or not secrets.compare_digest(expected, provided):
                raise BackendError("CSRF_REJECTED", "CSRF token required")
        token = cookie
    if not token:
        raise BackendError("AUTH_INVALID", "Bearer authentication required")
    provider: IdentityProvider | None = request.app.state.identity_provider
    if provider is None:
        raise BackendError("IDENTITY_UNAVAILABLE", "Identity service unavailable")
    return provider.authenticate(token)
