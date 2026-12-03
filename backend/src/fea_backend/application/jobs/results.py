from uuid import UUID

from fea_backend.application.projects.service import WorkFactory
from fea_backend.application.security.service import AuthorizationService
from fea_backend.domain.execution import AnyPublishedResult, PublishedResult
from fea_backend.domain.queries import ResultDescriptor
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError


class ResultService:
    def __init__(self, authorization: AuthorizationService, work: WorkFactory) -> None:
        self.authorization, self.work = authorization, work

    def delete(self, identity: AuthenticatedIdentity, project_id: UUID, result_id: UUID) -> None:
        scope = self.authorization.revalidate(identity, project_id, "project:manage")[1]
        with self.work(scope) as uow:
            uow.results.tombstone(result_id)
            uow.commit()

    def for_job(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        job_id: UUID,
    ) -> PublishedResult:
        value = self.for_job_any(identity, project_id, job_id)
        if not isinstance(value, PublishedResult):
            raise BackendError(
                "RESULT_ANALYSIS_UNSUPPORTED", "Use the typed modal result endpoints"
            )
        return value

    def for_job_any(
        self, identity: AuthenticatedIdentity, project_id: UUID, job_id: UUID
    ) -> AnyPublishedResult:
        scope = self.authorization.revalidate(identity, project_id, "results:read")[1]
        with self.work(scope) as uow:
            return uow.results.for_job(job_id)

    def for_jobs(
        self, identity: AuthenticatedIdentity, project_id: UUID, revision_id: UUID,
        job_ids: tuple[UUID, ...],
    ) -> tuple[AnyPublishedResult, ...]:
        scope = self.authorization.revalidate(identity, project_id, "results:read")[1]
        with self.work(scope) as uow:
            return uow.results.for_jobs(revision_id, job_ids)

    def descriptors_for_jobs(
        self, identity: AuthenticatedIdentity, project_id: UUID, job_ids: tuple[UUID, ...]
    ) -> tuple[ResultDescriptor, ...]:
        scope = self.authorization.revalidate(identity, project_id, "results:read")[1]
        with self.work(scope) as uow:
            return uow.results.descriptors_for_jobs(job_ids)

    def get(
        self, identity: AuthenticatedIdentity, project_id: UUID, result_id: UUID
    ) -> PublishedResult:
        value = self.get_any(identity, project_id, result_id)
        if not isinstance(value, PublishedResult):
            raise BackendError(
                "RESULT_ANALYSIS_UNSUPPORTED", "Use the typed modal result endpoints"
            )
        return value

    def get_any(
        self, identity: AuthenticatedIdentity, project_id: UUID, result_id: UUID
    ) -> AnyPublishedResult:
        scope = self.authorization.revalidate(identity, project_id, "results:read")[1]
        with self.work(scope) as uow:
            return uow.results.get(result_id)
