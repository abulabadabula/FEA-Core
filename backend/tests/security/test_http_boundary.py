"""HTTP-only isolation uses this explicit test provider, not as database evidence."""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import uuid4

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from fea_backend.api.app import create_app
from fea_backend.api.dependencies.security import current_identity
from fea_backend.config import Settings
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError


class TransportFixture:
    def authenticate(self, token):
        if token != "test-only-transport-credential":
            raise BackendError("AUTH_INVALID", "Authentication failed")
        return AuthenticatedIdentity(
            principal_id=uuid4(), kind="local", expires_at=datetime.now(UTC) + timedelta(minutes=1)
        )


def client(cookie=False):
    app = create_app(Settings(cookie_auth=cookie), identity_provider=TransportFixture())

    @app.post("/test-only-write")
    def write(identity: Annotated[AuthenticatedIdentity, Depends(current_identity)]):
        return {"ok": True}

    return TestClient(app, base_url="http://127.0.0.1")


def test_missing_invalid_and_valid_bearer():
    with client() as http:
        assert http.get("/api/v1/auth/me").status_code == 401
        assert (
            http.get("/api/v1/auth/me", headers={"Authorization": "Bearer wrong"}).status_code
            == 401
        )
        response = http.get(
            "/api/v1/auth/me",
            headers={
                "Authorization": "Bearer test-only-transport-credential",
                "Origin": "http://localhost:5173",
            },
        )
        assert response.status_code == 200
        assert "test-only-transport-credential" not in response.text


@pytest.mark.parametrize(
    "headers",
    [{"Origin": "null"}, {"Origin": "https://attacker.example"}, {"Sec-Fetch-Site": "cross-site"}],
)
def test_loopback_origin(headers):
    with client() as http:
        assert http.get("/api/v1/health/live", headers=headers).status_code == 403


def test_host_and_url_credentials():
    with client() as http:
        assert (
            http.get("/api/v1/health/live", headers={"Host": "attacker.example"}).status_code == 400
        )
        assert http.get("/api/v1/auth/me?access_token=wrong").status_code == 403


def test_cookie_csrf_is_opt_in():
    with client(cookie=True) as http:
        http.cookies.set("fea_session", "test-only-transport-credential")
        origin = {"Origin": "http://localhost:5173"}
        assert http.post("/test-only-write", headers=origin).status_code == 403
        http.cookies.set("fea_csrf", "test-only-csrf")
        assert (
            http.post(
                "/test-only-write", headers={**origin, "X-CSRF-Token": "test-only-csrf"}
            ).status_code
            == 200
        )
        assert http.get("/api/v1/auth/me").status_code == 403
    with client() as http:
        http.cookies.set("fea_session", "test-only-transport-credential")
        assert http.get("/api/v1/auth/me", headers=origin).status_code == 401


def test_configuration_does_not_allow_wildcards_or_shared_local_tokens():
    with pytest.raises(ValueError):
        Settings(allowed_origins=("*",))
    with pytest.raises(ValueError):
        Settings(local_token="fixed")


def test_generated_openapi_describes_actual_authenticated_routes():
    schema = create_app().openapi()
    assert schema["paths"]["/api/v1/auth/me"]["get"]["security"] == [{"HTTPBearer": []}]
    assert "/api/v1/analysis-jobs" not in schema["paths"]


def test_explicit_team_oidc_configuration_and_allowed_cross_site_origin():
    configured = Settings(
        profile="local-team",
        database_url="postgresql://test:test@127.0.0.1/test",
        identity_issuer="https://identity.example",
        identity_audience="fea",
        identity_jwks_url="https://identity.example/jwks",
        allowed_origins=("https://ui.example",),
        allowed_hosts=("api.example",),
    )
    app = create_app(configured, identity_provider=TransportFixture())
    with TestClient(app, base_url="https://api.example") as http:
        assert (
            http.get(
                "/api/v1/auth/me",
                headers={
                    "Origin": "https://ui.example",
                    "Sec-Fetch-Site": "cross-site",
                    "Authorization": "Bearer test-only-transport-credential",
                },
            ).status_code
            == 200
        )
