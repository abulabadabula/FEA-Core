"""Canonical axial-only review/jobs and bounded immutable member/DOF/state pages."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response

from fea_backend.api.jobs import Identity, jobs
from fea_backend.api.modal import modal_queries
from fea_backend.application.result_queries.unilateral import AxialService
from fea_backend.domain.unilateral_task import (
    AxialRequest, AxialReview, AxialSubmission, AxialStatus, AxialQuery,
    AxialStatePage, AxialDofPage, AxialTransitionPage,
)

router = APIRouter(prefix="/api/v1/projects/{project_id}")


def axial(request: Request) -> AxialService:
    return AxialService(jobs(request), modal_queries(request).artifacts)


Service = Annotated[AxialService, Depends(axial)]


@router.post("/analysis-plans/{plan_id}/axial-review")
def review(project_id: UUID, plan_id: UUID, body: AxialRequest, identity: Identity,
           service: Service, response: Response) -> AxialReview:
    response.headers["Cache-Control"] = "private, no-store"
    return service.review(identity, project_id, plan_id, body)


@router.post("/analysis-plans/{plan_id}/axial-jobs", status_code=202)
def submit(project_id: UUID, plan_id: UUID, body: AxialSubmission, identity: Identity,
           service: Service, response: Response,
           key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)]) -> AxialStatus:
    value = service.submit(identity, project_id, plan_id, body, key)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = f"/api/v1/projects/{project_id}/axial-jobs/{value.job.job_id}"
    return value


@router.get("/axial-jobs/{job_id}")
def status(project_id: UUID, job_id: UUID, identity: Identity, service: Service,
           response: Response) -> AxialStatus:
    response.headers["Cache-Control"] = "private, no-store"
    return service.status(identity, project_id, job_id)


@router.post("/axial-jobs/{job_id}/states")
def states(project_id: UUID, job_id: UUID, body: AxialQuery, identity: Identity,
           service: Service, response: Response) -> AxialStatePage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.states(identity, project_id, job_id, body)


@router.post("/axial-jobs/{job_id}/dofs")
def dofs(project_id: UUID, job_id: UUID, body: AxialQuery, identity: Identity,
         service: Service, response: Response) -> AxialDofPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.dofs(identity, project_id, job_id, body)


@router.post("/axial-jobs/{job_id}/transitions")
def transitions(project_id: UUID, job_id: UUID, body: AxialQuery, identity: Identity,
                service: Service, response: Response) -> AxialTransitionPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.transitions(identity, project_id, job_id, body)
