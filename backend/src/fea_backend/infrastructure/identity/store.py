"""Trusted runtime role calls narrow authentication functions, never selects secret tables."""

from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.security import ACTIONS, AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import database_error, ensure_runtime_role
from fea_backend.infrastructure.identity.tokens import token_digest


class PostgresIdentityStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def authenticate_opaque(self, token: str, *, allow_local: bool) -> AuthenticatedIdentity:
        hashed = token_digest(token)
        try:
            with self.engine.begin() as conn:
                ensure_runtime_role(conn)
                row = (
                    conn.execute(
                        text("SELECT * FROM fea.authenticate_token(:hash)"),
                        {"hash": hashed},
                    )
                    .mappings()
                    .one_or_none()
                )
                if row is None or row["kind"] == "local" and not allow_local:
                    raise BackendError("AUTH_INVALID", "Authentication failed")
                return AuthenticatedIdentity.model_validate(
                    {
                        "principal_id": row["user_id"],
                        "kind": row["kind"],
                        "credential_id": row["credential_id"],
                        "tenant_id": row["tenant_id"],
                        "project_id": row["project_id"],
                        "scope_cap": row["scopes"],
                        "expires_at": row["expires_at"],
                    }
                )
        except DBAPIError:
            raise BackendError("IDENTITY_UNAVAILABLE", "Identity service unavailable") from None

    def resolve(self, issuer: str, subject: str) -> tuple[UUID, UUID] | None:
        try:
            with self.engine.begin() as conn:
                ensure_runtime_role(conn)
                row = conn.execute(
                    text("SELECT * FROM fea.resolve_identity(:issuer,:subject)"),
                    {"issuer": issuer, "subject": subject},
                ).one_or_none()
                return (row[0], row[1]) if row is not None else None
        except DBAPIError:
            raise BackendError("IDENTITY_UNAVAILABLE", "Identity service unavailable") from None

    def project_access(
        self, identity: AuthenticatedIdentity, project_id: UUID
    ) -> tuple[ProjectScope, frozenset[str]] | None:
        try:
            with self.engine.begin() as conn:
                ensure_runtime_role(conn)
                conn.execute(
                    text("""SELECT
                    set_config('fea.principal_id', :user, true),
                    set_config('fea.project_id', :project, true),
                    set_config('fea.tenant_id', '', true),
                    set_config('fea.credential_id', :credential, true),
                    set_config('fea.binding_id', :binding, true),
                    set_config('fea.identity_expires_at', :expires, true),
                    set_config('statement_timeout', '5000', true)
                """),
                    {
                        "user": str(identity.principal_id),
                        "project": str(project_id),
                        "credential": str(identity.credential_id) if identity.credential_id else "",
                        "binding": str(identity.identity_binding_id)
                        if identity.identity_binding_id
                        else "",
                        "expires": identity.expires_at.isoformat(),
                    },
                )
                tenant = conn.scalar(
                    text(
                        "SELECT tenant_id FROM fea.projects "
                        "WHERE id=:project AND deleted_at IS NULL"
                    ),
                    {"project": project_id},
                )
                if tenant is None:
                    return None
                actions = conn.scalars(
                    text("""
                    SELECT action FROM unnest(CAST(:actions AS text[])) AS action
                    WHERE fea.can_project(:tenant,:project,action)
                """),
                    {"actions": sorted(ACTIONS), "tenant": tenant, "project": project_id},
                ).all()
                return ProjectScope(
                    tenant_id=tenant,
                    project_id=project_id,
                    principal_id=identity.principal_id,
                    credential_id=identity.credential_id,
                    identity_binding_id=identity.identity_binding_id,
                    identity_expires_at=identity.expires_at,
                ), frozenset(actions)
        except DBAPIError as exc:
            raise database_error(exc) from None


class TokenIdentityProvider:
    def __init__(
        self, store: PostgresIdentityStore, *, allow_local: bool, oidc: object | None = None
    ) -> None:
        self.store, self.allow_local = store, allow_local
        self.oidc = oidc

    def authenticate(self, token: str) -> AuthenticatedIdentity:
        if token.startswith("fea_"):
            return self.store.authenticate_opaque(token, allow_local=self.allow_local)
        from fea_backend.infrastructure.identity.oidc import OIDCProvider

        if isinstance(self.oidc, OIDCProvider):
            return self.oidc.authenticate(token)
        raise BackendError("AUTH_INVALID", "Authentication failed")
