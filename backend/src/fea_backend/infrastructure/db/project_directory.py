"""Project discovery is the only read with no selected project; child RLS stays scoped."""

from uuid import UUID

from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError

from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.persistence import Project
from fea_backend.domain.publication import ProjectPage
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import database_error, ensure_runtime_role
from fea_backend.infrastructure.db.mappings import ProjectRow


class PostgresProjectDirectory:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def _context(
        self, identity: AuthenticatedIdentity, tenant_id: UUID, project_id: UUID | None
    ) -> dict[str, str]:
        return {
            "principal": str(identity.principal_id),
            "tenant": str(tenant_id),
            "project": str(project_id) if project_id else "",
            "credential": str(identity.credential_id) if identity.credential_id else "",
            "binding": str(identity.identity_binding_id) if identity.identity_binding_id else "",
            "expires": identity.expires_at.isoformat(),
        }

    def creation_scope(
        self, identity: AuthenticatedIdentity, tenant_id: UUID, project_id: UUID
    ) -> ProjectScope:
        if "project:manage" not in identity.scope_cap:
            raise BackendError("ACTION_FORBIDDEN", "Project creation is not permitted")
        try:
            with self.engine.begin() as conn:
                ensure_runtime_role(conn)
                conn.execute(text(CONTEXT), self._context(identity, tenant_id, project_id))
                allowed = conn.scalar(
                    text("""SELECT fea.can_project(:tenant,:project,'project:manage')
                    AND EXISTS(SELECT 1 FROM fea.memberships WHERE tenant_id=:tenant
                    AND user_id=:principal AND active AND role IN ('owner','admin'))"""),
                    {
                        "tenant": tenant_id,
                        "project": project_id,
                        "principal": identity.principal_id,
                    },
                )
                if not allowed:
                    raise BackendError("ACTION_FORBIDDEN", "Project creation is not permitted")
            return ProjectScope(
                tenant_id=tenant_id,
                project_id=project_id,
                principal_id=identity.principal_id,
                credential_id=identity.credential_id,
                identity_binding_id=identity.identity_binding_id,
                identity_expires_at=identity.expires_at,
            )
        except DBAPIError as exc:
            raise database_error(exc) from None

    def list(
        self, identity: AuthenticatedIdentity, tenant_id: UUID, limit: int, offset: int
    ) -> ProjectPage:
        if not identity.scope_cap & {"model:read", "project:manage"}:
            return ProjectPage(items=(), next_offset=None)
        try:
            with self.engine.begin() as conn:
                ensure_runtime_role(conn)
                conn.execute(text(CONTEXT), self._context(identity, tenant_id, None))
                rows = (
                    conn.execute(
                        select(ProjectRow)
                        .where(ProjectRow.tenant_id == tenant_id, ProjectRow.deleted_at.is_(None))
                        .order_by(ProjectRow.created_at, ProjectRow.id)
                        .limit(limit + 1)
                        .offset(offset)
                    )
                    .mappings()
                    .all()
                )
                items = tuple(
                    Project(
                        project_id=r["id"],
                        tenant_id=r["tenant_id"],
                        name=r["name"],
                        created_by=r["created_by"],
                        created_at=r["created_at"],
                    )
                    for r in rows[:limit]
                )
                return ProjectPage(
                    items=items, next_offset=offset + limit if len(rows) > limit else None
                )
        except DBAPIError as exc:
            raise database_error(exc) from None


CONTEXT = """SELECT set_config('fea.principal_id',:principal,true),
 set_config('fea.tenant_id',:tenant,true), set_config('fea.project_id',:project,true),
 set_config('fea.credential_id',:credential,true),set_config('fea.binding_id',:binding,true),
 set_config('fea.identity_expires_at',:expires,true),set_config('statement_timeout','5000',true)"""
