"""Explicit EB initial-force second-order workflow on existing frozen model/load plans."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response

from fea_backend.api.jobs import Identity, jobs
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
           identity: Identity, service: Service, response: Response) -> PDeltaReview:
    response.headers["Cache-Control"] = "private, no-store"
    return service.review(identity, project_id, plan_id, body)


@router.post("/analysis-plans/{plan_id}/pdelta-jobs", status_code=202)
def submit(project_id: UUID, plan_id: UUID, body: PDeltaSubmission, identity: Identity,
           service: Service, response: Response,
           key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)]) -> PDeltaStatus:
    value = service.submit(identity, project_id, plan_id, body, key)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = f"/api/v1/projects/{project_id}/pdelta-jobs/{value.job.job_id}"
    return value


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
