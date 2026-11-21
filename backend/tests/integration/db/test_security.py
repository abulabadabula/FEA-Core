import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import DBAPIError

from fea_backend.api.app import create_app
from fea_backend.application.security.service import AuthorizationService
from fea_backend.config import Settings
from fea_backend.domain.security import ACTIONS, AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import (
    CredentialRow,
    IdentityBindingRow,
    MembershipRow,
    ProjectMembershipRow,
    UserRow,
)
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.infrastructure.identity.admin import IdentityAdministrator, write_credential_file
from fea_backend.infrastructure.identity.oidc import OIDCProvider
from fea_backend.infrastructure.identity.store import PostgresIdentityStore, TokenIdentityProvider

pytestmark = pytest.mark.postgres
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def security_graph(scopes, make_graph):
    a, _, b = scopes
    owners = [a, b]
    projects = [
        a,
        a.model_copy(update={"project_id": uuid4()}),
        b,
        b.model_copy(update={"project_id": uuid4()}),
    ]
    for scope in projects:
        make_graph(scope)
    return owners, projects


def add_actor(admin_engine, tenant, project, role):
    user = uuid4()
    with admin_engine.begin() as conn:
        conn.execute(insert(UserRow).values(id=user, external_subject="security-test:" + str(user)))
        conn.execute(insert(MembershipRow).values(tenant_id=tenant, user_id=user, role=role))
        conn.execute(
            insert(ProjectMembershipRow).values(
                tenant_id=tenant, project_id=project, user_id=user, role=role
            )
        )
    return AuthenticatedIdentity(
        principal_id=user, kind="oidc", expires_at=datetime.now(UTC) + timedelta(hours=1)
    )


EXPECTED = {
    "viewer": {"model:read", "results:read"},
    "analyst": {
        "model:read",
        "results:read",
        "analysis:submit",
        "analysis:cancel",
        "results:export",
    },
    "editor": {
        "model:read",
        "model:write",
        "results:read",
        "results:export",
        "analysis:submit",
        "analysis:cancel",
        "proposal:apply",
        "optimization:run",
    },
    "admin": set(ACTIONS),
    "owner": set(ACTIONS),
}


@pytest.mark.parametrize("tenant_index", [0, 1])
@pytest.mark.parametrize("role", ["viewer", "analyst", "editor", "admin", "owner"])
def test_two_tenants_two_projects_role_matrix(
    admin_engine, app_engine, security_graph, role, tenant_index
):
    _, projects = security_graph
    own = projects[tenant_index * 2]
    identity = add_actor(admin_engine, own.tenant_id, own.project_id, role)
    auth = AuthorizationService(PostgresIdentityStore(app_engine))
    for action in sorted(ACTIONS):
        if action in EXPECTED[role]:
            principal, scope = auth.require(
                identity,
                own.project_id,
                action,
                resource_owner_id=identity.principal_id if action == "analysis:cancel" else None,
            )
            assert principal.scopes == EXPECTED[role]
            assert scope.tenant_id == own.tenant_id
        else:
            with pytest.raises(BackendError) as failure:
                auth.require(
                    identity,
                    own.project_id,
                    action,
                    resource_owner_id=identity.principal_id
                    if action == "analysis:cancel"
                    else None,
                )
            assert failure.value.code == "ACTION_FORBIDDEN"
    sibling = projects[tenant_index * 2 + 1]
    if role in {"owner", "admin"}:
        auth.require(identity, sibling.project_id, "model:write")
    else:
        with pytest.raises(BackendError) as failure:
            auth.require(identity, sibling.project_id, "model:read")
        assert failure.value.code == "RESOURCE_NOT_FOUND"
    for other in projects[(1 - tenant_index) * 2 : (1 - tenant_index) * 2 + 2]:
        with pytest.raises(BackendError) as failure:
            auth.require(identity, other.project_id, "model:read")
        assert failure.value.code == "RESOURCE_NOT_FOUND"


@pytest.mark.parametrize("role", ["viewer", "analyst", "editor"])
def test_rls_enforces_write_even_without_application_action_check(
    admin_engine,
    app_engine,
    security_graph,
    role,
):
    scope = security_graph[1][0]
    identity = add_actor(admin_engine, scope.tenant_id, scope.project_id, role)
    _, guarded = AuthorizationService(PostgresIdentityStore(app_engine)).require(
        identity, scope.project_id, "model:read"
    )
    if role == "editor":
        with PostgresUnitOfWork(app_engine, guarded) as uow:
            uow.models.create("Editor may write", 2)
            uow.commit()
    else:
        with pytest.raises(BackendError) as failure:
            with PostgresUnitOfWork(app_engine, guarded) as uow:
                uow.models.create("RLS must reject", 2)
                uow.commit()
        assert failure.value.code == "DB_ACCESS_DENIED"


def test_cancel_owner_and_revalidation_after_project_membership_revoked(
    admin_engine,
    app_engine,
    security_graph,
):
    scope = security_graph[1][0]
    identity = add_actor(admin_engine, scope.tenant_id, scope.project_id, "analyst")
    auth = AuthorizationService(PostgresIdentityStore(app_engine))
    auth.require(
        identity, scope.project_id, "analysis:cancel", resource_owner_id=identity.principal_id
    )
    with pytest.raises(BackendError):
        auth.require(identity, scope.project_id, "analysis:cancel")
    with pytest.raises(BackendError) as failure:
        auth.require(identity, scope.project_id, "analysis:cancel", resource_owner_id=uuid4())
    assert failure.value.code == "ACTION_FORBIDDEN"
    with admin_engine.begin() as conn:
        conn.execute(
            update(ProjectMembershipRow)
            .where(ProjectMembershipRow.user_id == identity.principal_id)
            .values(active=False)
        )
    for action in ["model:read", "analysis:submit", "results:read", "results:export"]:
        with pytest.raises(BackendError) as failure:
            auth.revalidate(identity, scope.project_id, action)
        assert failure.value.code == "RESOURCE_NOT_FOUND"


def test_service_account_scope_revocation_and_captured_worker_scope(
    admin_engine,
    app_engine,
    security_graph,
):
    owner, sibling = security_graph[1][:2]
    admin = IdentityAdministrator(admin_engine)
    issued = admin.issue_service(
        owner, frozenset({"model:read", "analysis:submit", "results:read"})
    )
    store = PostgresIdentityStore(app_engine)
    provider = TokenIdentityProvider(store, allow_local=False)
    identity = provider.authenticate(issued.token)
    auth = AuthorizationService(store)
    _, worker_scope = auth.require(identity, owner.project_id, "analysis:submit")
    with pytest.raises(BackendError) as failure:
        auth.require(identity, owner.project_id, "model:write")
    assert failure.value.code == "ACTION_FORBIDDEN"
    with pytest.raises(BackendError) as failure:
        auth.require(identity, sibling.project_id, "model:read")
    assert failure.value.code == "RESOURCE_NOT_FOUND"
    admin.revoke(issued.credential_id)
    with pytest.raises(BackendError) as failure:
        provider.authenticate(issued.token)
    assert failure.value.code == "AUTH_INVALID"
    with pytest.raises(BackendError):
        auth.revalidate(identity, owner.project_id, "results:read")
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, worker_scope) as uow:
            uow.models.create("Revoked worker cannot write", 2)
            uow.commit()
    assert failure.value.code == "DB_ACCESS_DENIED"


def test_service_expiry_and_no_admin_delegation(admin_engine, app_engine, security_graph):
    owner = security_graph[1][0]
    admin = IdentityAdministrator(admin_engine)
    with pytest.raises(BackendError):
        admin.issue_service(owner, frozenset({"project:manage"}))
    with pytest.raises(BackendError):
        admin.issue_service(owner, frozenset({"model:read"}), lifetime=timedelta(days=91))
    issued = admin.issue_service(owner, frozenset({"model:read"}))
    with admin_engine.begin() as conn:
        conn.execute(
            update(CredentialRow)
            .where(CredentialRow.id == issued.credential_id)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    with pytest.raises(BackendError) as failure:
        PostgresIdentityStore(app_engine).authenticate_opaque(issued.token, allow_local=False)
    assert failure.value.code == "AUTH_INVALID"


def test_local_bootstrap_file_rotation_revocation_without_cloud(
    admin_url,
    admin_engine,
    app_engine,
    tmp_path,
):
    admin = IdentityAdministrator(admin_engine)

    def failed_delivery(issued):
        raise RuntimeError("test-only delivery failure")

    with pytest.raises(RuntimeError):
        admin.bootstrap_local(deliver=failed_delivery)
    credential_file = tmp_path / "local-session.json"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/local_identity.py"),
            "bootstrap",
            "--output",
            str(credential_file),
        ],
        cwd=ROOT,
        env={**os.environ, "FEA_IDENTITY_ADMIN_DATABASE_URL": admin_url},
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert result.returncode == 0, "Local identity CLI failed (credentials suppressed)"
    payload = json.loads(credential_file.read_text("utf-8"))
    assert payload["token"] not in result.stdout + result.stderr
    store = PostgresIdentityStore(app_engine)
    old = store.authenticate_opaque(payload["token"], allow_local=True)
    assert old.kind == "local"
    with pytest.raises(BackendError):
        store.authenticate_opaque(payload["token"], allow_local=False)
    with pytest.raises(BackendError, match="already exists"):
        admin.bootstrap_local()
    rotated = admin.rotate_local(
        old.credential_id,
        deliver=lambda issued: write_credential_file(tmp_path / "rotated.json", issued),
    )
    assert rotated.token not in repr(rotated)
    with pytest.raises(BackendError):
        admin.rotate_local(old.credential_id)
    with pytest.raises(BackendError):
        store.authenticate_opaque(payload["token"], allow_local=True)
    assert (
        store.authenticate_opaque(rotated.token, allow_local=True).principal_id == old.principal_id
    )
    with pytest.raises(FileExistsError):
        write_credential_file(credential_file, rotated)
    with admin_engine.connect() as conn:
        hashes = conn.scalars(
            select(CredentialRow.token_hash).where(CredentialRow.user_id == old.principal_id)
        ).all()
        assert all(len(value) == 64 and payload["token"] not in value for value in hashes)
    admin.revoke(rotated.credential_id)
    with pytest.raises(BackendError):
        store.authenticate_opaque(rotated.token, allow_local=True)


def test_private_secret_tables_and_unsafe_identity_role(admin_engine, app_engine):
    for table in ["auth_credentials", "identity_bindings"]:
        with pytest.raises(DBAPIError):
            with app_engine.connect() as conn:
                conn.execute(text(f"SELECT * FROM fea.{table}"))
    with pytest.raises(BackendError) as failure:
        PostgresIdentityStore(admin_engine).resolve("https://identity.example", "someone")
    assert failure.value.code == "UNSAFE_DATABASE_ROLE"


def test_authenticated_api_uses_real_service_credential_and_rls(
    admin_engine,
    app_url,
    security_graph,
):
    owner, sibling = security_graph[1][:2]
    issued = IdentityAdministrator(admin_engine).issue_service(
        owner, frozenset({"model:read", "results:read"})
    )
    app = create_app(Settings(database_url=app_url))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        headers = {"Authorization": "Bearer " + issued.token, "Origin": "http://localhost:5173"}
        assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
        response = client.get(f"/api/v1/projects/{owner.project_id}/permissions", headers=headers)
        assert response.status_code == 200
        assert response.json()["scopes"] == ["model:read", "results:read"]
        assert (
            client.get(
                f"/api/v1/projects/{sibling.project_id}/permissions", headers=headers
            ).status_code
            == 404
        )
        assert issued.token not in response.text


def test_oidc_binding_revocation_is_applied_to_existing_identity(
    admin_engine,
    app_engine,
    security_graph,
):
    scope = security_graph[1][0]
    admin = IdentityAdministrator(admin_engine)
    binding = admin.bind_oidc(scope.principal_id, "https://identity.example", "existing-owner")
    store = PostgresIdentityStore(app_engine)
    assert store.resolve("https://identity.example", "existing-owner") == (
        scope.principal_id,
        binding,
    )
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = {
        **jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True),
        "kid": "db-binding-key",
        "alg": "RS256",
    }
    # Only external key retrieval is test-only; signature and DB binding are real.
    provider = OIDCProvider(
        "https://identity.example",
        "fea-tests",
        "https://identity.example/jwks",
        store,
        fetch=lambda url: {"keys": [public_jwk]},
    )
    now = int(datetime.now(UTC).timestamp())
    token = jwt.encode(
        {
            "iss": "https://identity.example",
            "aud": "fea-tests",
            "sub": "existing-owner",
            "iat": now - 1,
            "exp": now + 60,
            "user_id": str(uuid4()),
        },
        key,
        algorithm="RS256",
        headers={"kid": "db-binding-key"},
    )
    identity = provider.authenticate(token)
    assert identity.principal_id == scope.principal_id
    auth = AuthorizationService(store)
    auth.require(identity, scope.project_id, "model:read")
    with admin_engine.begin() as conn:
        conn.execute(
            update(IdentityBindingRow).where(IdentityBindingRow.id == binding).values(active=False)
        )
    assert store.resolve("https://identity.example", "existing-owner") is None
    with pytest.raises(BackendError):
        provider.authenticate(token)
    with pytest.raises(BackendError):
        auth.revalidate(identity, scope.project_id, "results:export")
