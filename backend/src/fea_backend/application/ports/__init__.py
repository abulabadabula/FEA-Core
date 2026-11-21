"""Protocols only. Implementations are delivered by their owning modules."""

from typing import Protocol
from uuid import UUID

from fea_backend.application.ports.artifacts import ArtifactStore as ArtifactStore
from fea_backend.application.ports.repositories import RevisionRepository as RevisionRepository
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.jobs import AnalysisJob, JobOptions
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.solvers.base import SolverAdapter as SolverAdapter


class JobDispatcher(Protocol):
    def submit(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision_id: UUID,
        request: PlanInput,
        idempotency_key: str,
        options: JobOptions | None = None,
    ) -> AnalysisJob: ...
