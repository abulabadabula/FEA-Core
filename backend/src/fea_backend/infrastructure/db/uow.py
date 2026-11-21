"""One authenticated project scope per short transaction; rollback unless committed."""

from types import TracebackType
from typing import Self

from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from fea_backend.domain.contracts import ProjectScope
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.artifacts import PostgresArtifactRepository
from fea_backend.infrastructure.db.engine import database_error, ensure_runtime_role
from fea_backend.infrastructure.db.jobs import PostgresJobRepository, PostgresPlanRepository
from fea_backend.infrastructure.db.proposals import PostgresProposalRepository
from fea_backend.infrastructure.db.repositories import (
    PostgresBranchRepository,
    PostgresDraftRepository,
    PostgresModelRepository,
    PostgresProjectRepository,
    PostgresRevisionRepository,
)
from fea_backend.infrastructure.db.results import PostgresResultRepository


class PostgresUnitOfWork:
    def __init__(self, engine: Engine, scope: ProjectScope) -> None:
        self.engine = engine
        self.scope = scope
        self._session: Session | None = None
        self._finished = False

    def __enter__(self) -> Self:
        if self._session is not None:
            raise BackendError("TRANSACTION_ACTIVE", "Unit of work is already active")
        self._finished = False
        self._session = Session(self.engine, expire_on_commit=False, autobegin=False)
        try:
            self._session.begin()
            ensure_runtime_role(self._session)
            self._session.execute(
                text("""
                SELECT set_config('fea.tenant_id', :tenant, true),
                       set_config('fea.principal_id', :principal, true),
                       set_config('fea.project_id', :project, true),
                       set_config('fea.credential_id', :credential, true),
                       set_config('fea.binding_id', :binding, true),
                       set_config('fea.identity_expires_at', :expires, true),
                       set_config('statement_timeout', '15000', true),
                       set_config('lock_timeout', '5000', true),
                       set_config('idle_in_transaction_session_timeout', '30000', true)
            """),
                {
                    "tenant": str(self.scope.tenant_id),
                    "principal": str(self.scope.principal_id),
                    "project": str(self.scope.project_id),
                    "credential": str(self.scope.credential_id) if self.scope.credential_id else "",
                    "binding": str(self.scope.identity_binding_id)
                    if self.scope.identity_binding_id
                    else "",
                    "expires": self.scope.identity_expires_at.isoformat()
                    if self.scope.identity_expires_at
                    else "",
                },
            )
            active = self._session.scalar(
                text("""
                SELECT EXISTS (SELECT 1 FROM fea.memberships
                    WHERE tenant_id = :tenant AND user_id = :principal AND active)
            """),
                {"tenant": self.scope.tenant_id, "principal": self.scope.principal_id},
            )
            if not active:
                raise BackendError("PROJECT_ACCESS_DENIED", "No active tenant membership")
            return self
        except BaseException as exc:
            self._session.rollback()
            self._session.close()
            self._session = None
            if isinstance(exc, DBAPIError):
                raise database_error(exc) from None
            raise

    def _active(self) -> Session:
        if self._session is None or self._finished:
            raise BackendError("TRANSACTION_CLOSED", "Unit of work is not active")
        return self._session

    @property
    def projects(self) -> PostgresProjectRepository:
        return PostgresProjectRepository(self._active(), self.scope)

    @property
    def models(self) -> PostgresModelRepository:
        return PostgresModelRepository(self._active(), self.scope)

    @property
    def branches(self) -> PostgresBranchRepository:
        return PostgresBranchRepository(self._active(), self.scope)

    @property
    def drafts(self) -> PostgresDraftRepository:
        return PostgresDraftRepository(self._active(), self.scope)

    @property
    def revisions(self) -> PostgresRevisionRepository:
        return PostgresRevisionRepository(self._active(), self.scope)

    @property
    def artifacts(self) -> PostgresArtifactRepository:
        return PostgresArtifactRepository(self._active(), self.scope)

    @property
    def jobs(self) -> PostgresJobRepository:
        return PostgresJobRepository(self._active(), self.scope)

    @property
    def plans(self) -> PostgresPlanRepository:
        return PostgresPlanRepository(self._active(), self.scope)

    @property
    def results(self) -> PostgresResultRepository:
        return PostgresResultRepository(self._active(), self.scope)

    @property
    def proposals(self) -> PostgresProposalRepository:
        return PostgresProposalRepository(self._active(), self.scope)

    def commit(self) -> None:
        try:
            self._active().commit()
            self._finished = True
        except DBAPIError as exc:
            raise database_error(exc) from None

    def rollback(self) -> None:
        self._active().rollback()
        self._finished = True

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._session is not None:
            try:
                if self._session.in_transaction():
                    self._session.rollback()
            finally:
                self._session.close()
                self._session = None
                self._finished = True
        if isinstance(exc, DBAPIError):
            raise database_error(exc) from None
