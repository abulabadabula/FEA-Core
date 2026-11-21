"""Identity is established by a provider, never by model/request JSON."""

from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from fea_backend.domain.models import Contract

Action = Literal[
    "model:read",
    "model:write",
    "analysis:submit",
    "analysis:cancel",
    "analysis:cancel:any",
    "results:read",
    "results:export",
    "proposal:apply",
    "optimization:run",
    "project:manage",
]
ACTIONS: frozenset[str] = frozenset(
    {
        "model:read",
        "model:write",
        "analysis:submit",
        "analysis:cancel",
        "analysis:cancel:any",
        "results:read",
        "results:export",
        "proposal:apply",
        "optimization:run",
        "project:manage",
    }
)
ROLE_ACTIONS: dict[str, frozenset[str]] = {
    "viewer": frozenset({"model:read", "results:read"}),
    "analyst": frozenset(
        {"model:read", "results:read", "analysis:submit", "analysis:cancel", "results:export"}
    ),
    "editor": ACTIONS - {"project:manage", "analysis:cancel:any"},
    "admin": ACTIONS,
    "owner": ACTIONS,
}


class AuthenticatedIdentity(Contract):
    principal_id: UUID
    kind: Literal["local", "oidc", "service"]
    expires_at: AwareDatetime
    credential_id: UUID | None = None
    identity_binding_id: UUID | None = None
    tenant_id: UUID | None = None
    project_id: UUID | None = None
    scope_cap: frozenset[str] = Field(default_factory=lambda: ACTIONS)
