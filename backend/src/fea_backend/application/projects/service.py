from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from fea_backend.application.ports.repositories import UnitOfWork
from fea_backend.application.security.service import AuthorizationService
from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.persistence import Project
from fea_backend.domain.publication import ProjectPage
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError

WorkFactory = Callable[[ProjectScope], UnitOfWork]


def pagination(limit: int, offset: int = 0) -> None:
    if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
        raise BackendError("PAGINATION_INVALID", "Limit must be 1–100 and offset nonnegative")


class ProjectDirectory(Protocol):
    def creation_scope(
        self, identity: AuthenticatedIdentity, tenant_id: UUID, project_id: UUID
    ) -> ProjectScope: ...
    def list(
        self, identity: AuthenticatedIdentity, tenant_id: UUID, limit: int, offset: int
    ) -> ProjectPage: ...


class ProjectService:
    def __init__(
        self, authorization: AuthorizationService, work: WorkFactory, directory: ProjectDirectory
    ) -> None:
        self.authorization, self.work, self.directory = authorization, work, directory

    @staticmethod
    def _alive(identity: AuthenticatedIdentity) -> None:
        if identity.expires_at <= datetime.now(UTC):
            raise BackendError("AUTH_INVALID", "Authentication expired")

    def create(
        self,
        identity: AuthenticatedIdentity,
        tenant_id: UUID,
        name: str,
        project_id: UUID | None = None,
    ) -> Project:
        self._alive(identity)
        scope = self.directory.creation_scope(identity, tenant_id, project_id or uuid4())
        with self.work(scope) as uow:
            project = uow.projects.create(name)
            uow.commit()
            return project

    def list(
        self, identity: AuthenticatedIdentity, tenant_id: UUID, limit: int = 25, offset: int = 0
    ) -> ProjectPage:
        self._alive(identity)
        pagination(limit, offset)
        return self.directory.list(identity, tenant_id, limit, offset)

    def get(self, identity: AuthenticatedIdentity, project_id: UUID) -> Project:
        _, scope = self.authorization.require(identity, project_id, "model:read")
        with self.work(scope) as uow:
            return uow.projects.get()

    def rename(self, identity: AuthenticatedIdentity, project_id: UUID, name: str) -> Project:
        _, scope = self.authorization.require(identity, project_id, "project:manage")
        with self.work(scope) as uow:
            project = uow.projects.rename(name)
            uow.commit()
            return project

    def delete(self, identity: AuthenticatedIdentity, project_id: UUID) -> None:
        _, scope = self.authorization.require(identity, project_id, "project:manage")
        with self.work(scope) as uow:
            uow.projects.delete()
            uow.commit()
