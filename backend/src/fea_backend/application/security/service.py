from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from fea_backend.domain.contracts import Principal, ProjectScope
from fea_backend.domain.security import ACTIONS, AuthenticatedIdentity
from fea_backend.errors import BackendError


class IdentityProvider(Protocol):
    def authenticate(self, token: str) -> AuthenticatedIdentity: ...


class AccessStore(Protocol):
    def project_access(
        self, identity: AuthenticatedIdentity, project_id: UUID
    ) -> tuple[ProjectScope, frozenset[str]] | None: ...


class AuthorizationService:
    def __init__(self, store: AccessStore) -> None:
        self.store = store

    def require(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        action: str,
        *,
        resource_owner_id: UUID | None = None,
    ) -> tuple[Principal, ProjectScope]:
        if action not in ACTIONS:
            raise BackendError("ACTION_INVALID", "Unknown permission action")
        if identity.expires_at <= datetime.now(UTC):
            raise BackendError("AUTH_INVALID", "Authentication expired or revoked")
        resolved = self.store.project_access(identity, project_id)
        if resolved is None:
            raise BackendError("RESOURCE_NOT_FOUND", "Resource is unavailable")
        scope, actions = resolved
        effective = actions & identity.scope_cap
        if action not in effective:
            raise BackendError("ACTION_FORBIDDEN", "Action is not permitted")
        if (
            action == "analysis:cancel"
            and resource_owner_id is None
            and "analysis:cancel:any" not in effective
        ):
            raise BackendError("ACTION_FORBIDDEN", "Verified task owner required")
        if (
            action == "analysis:cancel"
            and resource_owner_id is not None
            and resource_owner_id != identity.principal_id
            and "analysis:cancel:any" not in effective
        ):
            raise BackendError("ACTION_FORBIDDEN", "Cannot cancel another principal's task")
        return Principal(
            principal_id=identity.principal_id, tenant_id=scope.tenant_id, scopes=effective
        ), scope

    def revalidate(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        action: str,
        *,
        resource_owner_id: UUID | None = None,
    ) -> tuple[Principal, ProjectScope]:
        """Required again before execution, SSE reconnect and refreshed downloads."""
        return self.require(identity, project_id, action, resource_owner_id=resource_owner_id)
