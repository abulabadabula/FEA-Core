"""Explicit EB initial-force second-order workflow on existing frozen model/load plans."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from fea_backend.api.jobs import Identity, jobs
from fea_backend.errors import BackendError
from fea_backend.workers.cloud.database import CloudJobRepository
from fea_backend.workers.cloud.policy import bounded_pdelta, require_cloud_pdelta
from fea_backend.api.modal import modal_queries
from fea_backend.application.result_queries.pdelta import PDeltaService
from fea_backend.domain.pdelta_task import (
    PDeltaRequest, PDeltaReview, PDeltaSubmission, PDeltaStatus,
    PDeltaQuery, PDeltaResponsePage, PDeltaIterationPage, PDeltaDeformation, PDeltaDeformationQuery, PDeltaMemberQuery, PDeltaMemberPage,
)

router = APIRouter(prefix="/api/v1/projects/{project_id}")


def pdelta(request: Request) -> PDeltaService:
    return PDeltaService(jobs(request), modal_queries(request).artifacts)


Service = Annotated[PDeltaService, Depends(pdelta)]


@router.post("/analysis-plans/{plan_id}/pdelta-review")
def review(project_id: UUID, plan_id: UUID, body: PDeltaRequest,
           identity: Identity, service: Service, response: Response, request: Request) -> PDeltaReview:
    settings = request.app.state.settings
    if settings.execution_mode == "vercel":
        require_cloud_pdelta(settings)
        bounded_pdelta(body.settings, body.wall_time_seconds, body.memory_mib)
    response.headers["Cache-Control"] = "private, no-store"
    return service.review(identity, project_id, plan_id, body)


@router.post("/analysis-plans/{plan_id}/pdelta-jobs", status_code=202)
def submit(project_id: UUID, plan_id: UUID, body: PDeltaSubmission, identity: Identity,
           service: Service, response: Response, request: Request,
           key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)]) -> PDeltaStatus:
    settings = request.app.state.settings
    cloud = settings.execution_mode == "vercel"
    if cloud:
        require_cloud_pdelta(settings)
        bounded_pdelta(body.task.settings, body.task.wall_time_seconds, body.task.memory_mib)
    value = service.submit(identity, project_id, plan_id, body, key)
    if cloud and value.job.state in {"queued", "retry_wait"}:
        from fea_backend.workers.cloud.dispatch import notify

        notify(service.jobs, identity, value.job, settings)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = f"/api/v1/projects/{project_id}/pdelta-jobs/{value.job.job_id}"
    return value


@router.get("/pdelta-result-jobs")
def result_jobs(project_id: UUID, identity: Identity, service: Service, response: Response,
                ids: Annotated[tuple[UUID, ...], Query(alias="job_id", min_length=1, max_length=100)]) -> tuple[UUID, ...]:
    scope = service.jobs.authorization.revalidate(identity, project_id, "results:read")[1]
    response.headers["Cache-Control"] = "private, no-store"
    with service.jobs.work(scope) as work:
        repository = work.jobs
        if not isinstance(repository, CloudJobRepository):
            raise BackendError("CLOUD_PLAN_UNSUPPORTED", "Cloud P-Delta retirement is unavailable")
        return repository.pdelta_result_jobs(ids)


@router.delete("/pdelta-jobs/{job_id}/result", status_code=204)
def delete_result(project_id: UUID, job_id: UUID, identity: Identity, service: Service) -> Response:
    scope = service.jobs.authorization.revalidate(identity, project_id, "project:manage")[1]
    with service.jobs.work(scope) as work:
        repository = work.jobs
        if not isinstance(repository, CloudJobRepository):
            raise BackendError("CLOUD_PLAN_UNSUPPORTED", "Cloud P-Delta retirement is unavailable")
        repository.tombstone_pdelta_result(job_id)
        work.commit()
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})


@router.get("/pdelta-jobs/{job_id}")
def status(project_id: UUID, job_id: UUID, identity: Identity, service: Service,
           response: Response) -> PDeltaStatus:
    response.headers["Cache-Control"] = "private, no-store"
    return service.status(identity, project_id, job_id)


@router.post("/pdelta-jobs/{job_id}/responses")
def responses(project_id: UUID, job_id: UUID, body: PDeltaQuery, identity: Identity,
              service: Service, response: Response) -> PDeltaResponsePage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.responses(identity, project_id, job_id, body)


@router.post("/pdelta-jobs/{job_id}/iterations")
def iterations(project_id: UUID, job_id: UUID, body: PDeltaQuery, identity: Identity,
               service: Service, response: Response) -> PDeltaIterationPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.iterations(identity, project_id, job_id, body)


@router.post("/pdelta-jobs/{job_id}/deformation")
def deformation(project_id: UUID, job_id: UUID, body: PDeltaDeformationQuery, identity: Identity,
                service: Service, response: Response) -> PDeltaDeformation:
    response.headers["Cache-Control"] = "private, no-store"
    return service.deformation(identity, project_id, job_id, body)


@router.post("/pdelta-jobs/{job_id}/member")
def member(project_id: UUID, job_id: UUID, body: PDeltaMemberQuery, identity: Identity,
           service: Service, response: Response) -> PDeltaMemberPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.member(identity, project_id, job_id, body)
