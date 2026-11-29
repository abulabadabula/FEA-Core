"""Bounded cleanup of obsolete runs at login and model open."""

from uuid import UUID

from fea_backend.application.jobs.runs import RunService
from fea_backend.application.jobs.service import JobService
from fea_backend.config import Settings
from fea_backend.domain.analysis_runs import CleanedAnalysisRun
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.workers.cloud.database import CloudJobRepository, CloudQueue


def cleanup_login_runs(
    jobs: JobService, identity: AuthenticatedIdentity, settings: Settings
) -> tuple[CleanedAnalysisRun, ...]:
    if not settings.cloud_analysis_enabled or settings.worker_database_url is None:
        return ()
    engine = make_engine(
        settings.worker_database_url.get_secret_value(), pool_size=1, max_overflow=0
    )
    try:
        queue = CloudQueue(engine, settings.queue_policy)
        runs = RunService(jobs)
        cleaned = []
        for project, run in queue.login_cleanup_candidates(identity.principal_id):
            try:
                for action in ("model:read", "results:read", "analysis:submit", "project:manage"):
                    jobs.authorization.revalidate(identity, project, action)
                jobs.authorization.revalidate(
                    identity, project, "analysis:cancel", resource_owner_id=identity.principal_id
                )
                if queue.stop_login_run(identity.principal_id, project, run):
                    outcome = runs.clear_stopped_run(identity, project, run)
                    if outcome is not None:
                        cleaned.append(outcome)
            except BackendError as exc:
                if exc.code not in {
                    "ACTION_FORBIDDEN", "PROJECT_ACCESS_DENIED", "RESOURCE_NOT_FOUND"
                }:
                    raise
        return tuple(cleaned)
    finally:
        engine.dispose()


def cleanup_model_runs(
    jobs: JobService,
    identity: AuthenticatedIdentity,
    settings: Settings,
    project: UUID,
    model: UUID,
) -> tuple[CleanedAnalysisRun, ...]:
    principal, scope = jobs.authorization.revalidate(identity, project, "model:read")
    with jobs.work(scope) as work:
        work.models.get(model)
        if settings.worker_database_url is None or not {
            "results:read", "analysis:submit", "analysis:cancel", "project:manage"
        } <= principal.scopes:
            return ()
        candidates = work.runs.model_recovery_candidates(model)
        repository = work.jobs
        pdelta_jobs = repository.model_pdelta_candidates(model) if isinstance(repository, CloudJobRepository) else ()
    if not (candidates or pdelta_jobs):
        return ()
    engine = make_engine(
        settings.worker_database_url.get_secret_value(), pool_size=1, max_overflow=0
    )
    try:
        queue = CloudQueue(engine, settings.queue_policy)
        runs = RunService(jobs)
        cleaned = []
        jobs.authorization.revalidate(
            identity, project, "analysis:cancel", resource_owner_id=identity.principal_id
        )
        queue.recover_model_pdelta(identity.principal_id, project, pdelta_jobs)
        for run in candidates:
            queue.stop_login_run(identity.principal_id, project, run, on_model_open=True)
            outcome = runs.clear_stopped_run(identity, project, run)
            if outcome is not None:
                cleaned.append(outcome)
        return tuple(cleaned)
    finally:
        engine.dispose()
