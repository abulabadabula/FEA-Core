"""Durable task HTTP operations; handlers never prepare/solve or start a worker."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from fea_backend.api.dependencies.security import current_identity
from fea_backend.application.jobs.service import JobService
from fea_backend.domain.jobs import AnalysisJob, JobEvent, JobState
from fea_backend.domain.models import Contract
from fea_backend.domain.queries import JobPage, SubmitJobRequest
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.telemetry import LOGGER, log_event

router = APIRouter(prefix="/api/v1/projects/{project_id}/analysis-jobs")
Identity = Annotated[AuthenticatedIdentity, Depends(current_identity)]


def jobs(request: Request) -> JobService:
    service = request.app.state.jobs
    if not isinstance(service, JobService):
        raise BackendError("DATABASE_UNAVAILABLE", "Job service is not configured")
    return service


Jobs = Annotated[JobService, Depends(jobs)]


class JobLinks(Contract):
    status: str
    events: str
    event_history: str
    cancel: str
    result: str


class JobResponse(AnalysisJob):
    links: JobLinks


class EventPage(Contract):
    items: tuple[JobEvent, ...]
    next_after: int
    has_more: bool


def job_response(job: AnalysisJob) -> JobResponse:
    base = f"/api/v1/projects/{job.project_id}/analysis-jobs/{job.job_id}"
    return JobResponse(
        **job.model_dump(),
        links=JobLinks(
            status=base,
            events=base + "/events",
            event_history=base + "/event-history",
            cancel=base + "/cancel",
            result=(
                f"/api/v1/projects/{job.project_id}/direct-history-jobs/{job.job_id}"
                if job.kind == "direct_history"
                else f"/api/v1/projects/{job.project_id}/material-static-jobs/{job.job_id}"
                if job.kind == "material_static"
                else f"/api/v1/projects/{job.project_id}/axial-jobs/{job.job_id}"
                if job.kind == "unilateral_axial"
                else f"/api/v1/projects/{job.project_id}/pdelta-jobs/{job.job_id}"
                if job.kind == "p_delta"
                else f"/api/v1/projects/{job.project_id}/history-jobs/{job.job_id}"
                if job.kind == "modal_history"
                else f"/api/v1/projects/{job.project_id}/spectrum-jobs/{job.job_id}"
                if job.kind == "response_spectrum"
                else f"/api/v1/projects/{job.project_id}/spectrum-exports/{job.job_id}"
                if job.kind == "spectrum_export"
                else base + "/result"
            ),
        ),
    )


@router.post("", status_code=202)
def submit_job(
    project_id: UUID,
    body: SubmitJobRequest,
    identity: Identity,
    service: Jobs,
    response: Response,
    request: Request,
    key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
) -> JobResponse:
    value = service.submit_plan(identity, project_id, body, key)
    if request.app.state.settings.execution_mode == "vercel" and (
        request.app.state.settings.cloud_analysis_enabled
    ):
        from fea_backend.workers.cloud.dispatch import notify

        notify(service, identity, value, request.app.state.settings)
    log_event(LOGGER, "job_submitted", job_id=str(value.job_id))
    response.headers["Location"] = f"/api/v1/projects/{project_id}/analysis-jobs/{value.job_id}"
    response.headers["Cache-Control"] = "private, no-store"
    return job_response(value)


@router.get("")
def list_jobs(
    project_id: UUID,
    identity: Identity,
    service: Jobs,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
    state: JobState | None = None,
) -> JobPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.list(identity, project_id, limit=limit, cursor=cursor, state=state)


@router.get("/free-budget")
def free_budget(
    project_id: UUID, identity: Identity, service: Jobs, request: Request, response: Response
) -> dict[str, Any]:
    from fea_backend.workers.cloud.database import CloudJobRepository
    from fea_backend.workers.cloud.policy import require_cloud_execution

    require_cloud_execution(request.app.state.settings)
    response.headers["Cache-Control"] = "private, no-store"
    scope = service.authorization.revalidate(identity, project_id, "model:read")[1]
    with service.work(scope) as work:
        repository = work.jobs
        if not isinstance(repository, CloudJobRepository):
            raise BackendError("CLOUD_ANALYSIS_PAUSED", "Free cloud budget is unavailable")
        return repository.compute_status()


@router.post("/{job_id}/delivery")
def redeliver_job(
    project_id: UUID, job_id: UUID, identity: Identity, service: Jobs, request: Request
) -> JobResponse:
    from fea_backend.workers.cloud.dispatch import deliver

    value = service.get(identity, project_id, job_id)
    return job_response(deliver(service, identity, value, request.app.state.settings, recover=True))


@router.get("/{job_id}")
def get_job(
    project_id: UUID, job_id: UUID, identity: Identity, service: Jobs, response: Response
) -> JobResponse:
    response.headers["Cache-Control"] = "private, no-store"
    return job_response(service.get(identity, project_id, job_id))


@router.post("/{job_id}/cancel")
def cancel_job(project_id: UUID, job_id: UUID, identity: Identity, service: Jobs) -> JobResponse:
    return job_response(service.cancel(identity, project_id, job_id))


@router.get("/{job_id}/event-history")
def event_history(
    project_id: UUID,
    job_id: UUID,
    identity: Identity,
    service: Jobs,
    after: Annotated[int, Query(ge=0, le=9223372036854775807)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> EventPage:
    # One bounded read determines both the page and lookahead. A later job read
    # could observe a new commit and falsely advertise more after an empty page.
    window = service.events(identity, project_id, job_id, after=after, limit=limit + 1)
    values = window[:limit]
    last = values[-1].sequence if values else after
    return EventPage(items=values, next_after=last, has_more=len(window) > limit)
