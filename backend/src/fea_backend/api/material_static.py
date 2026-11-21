"""Material-static review, durable jobs and bounded source-bound path curves."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response

from fea_backend.api.jobs import Identity, jobs
from fea_backend.api.modal import modal_queries
from fea_backend.application.result_queries.material_static import MaterialStaticService
from fea_backend.domain.material_static_task import (
    MaterialStaticRequest, MaterialStaticReview, MaterialStaticSubmission, MaterialStaticStatus,
    MaterialPathQuery, MaterialPathPage,
    MaterialStateQuery, MaterialHingePage, MaterialDofPage, MaterialIterationPage, MaterialLayerQuery, MaterialLayerPage,
)

router = APIRouter(prefix="/api/v1/projects/{project_id}")


def material_static(request: Request) -> MaterialStaticService:
    return MaterialStaticService(jobs(request), modal_queries(request).artifacts)


Service = Annotated[MaterialStaticService, Depends(material_static)]


@router.post("/analysis-plans/{plan_id}/material-static-review")
def review(project_id: UUID, plan_id: UUID, body: MaterialStaticRequest, identity: Identity,
           service: Service, response: Response) -> MaterialStaticReview:
    response.headers["Cache-Control"] = "private, no-store"
    return service.review(identity, project_id, plan_id, body)


@router.post("/analysis-plans/{plan_id}/material-static-jobs", status_code=202)
def submit(project_id: UUID, plan_id: UUID, body: MaterialStaticSubmission, identity: Identity,
           service: Service, response: Response,
           key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)]) -> MaterialStaticStatus:
    value = service.submit(identity, project_id, plan_id, body, key)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = f"/api/v1/projects/{project_id}/material-static-jobs/{value.job.job_id}"
    return value


@router.get("/material-static-jobs/{job_id}")
def status(project_id: UUID, job_id: UUID, identity: Identity, service: Service,
           response: Response) -> MaterialStaticStatus:
    response.headers["Cache-Control"] = "private, no-store"
    return service.status(identity, project_id, job_id)


@router.post("/material-static-jobs/{job_id}/path")
def path(project_id: UUID, job_id: UUID, body: MaterialPathQuery, identity: Identity,
         service: Service, response: Response) -> MaterialPathPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.path(identity, project_id, job_id, body)


@router.post("/material-static-jobs/{job_id}/hinges")
def hinges(project_id: UUID, job_id: UUID, body: MaterialStateQuery, identity: Identity,
           service: Service, response: Response) -> MaterialHingePage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.hinges(identity, project_id, job_id, body)


@router.post("/material-static-jobs/{job_id}/dofs")
def dofs(project_id: UUID, job_id: UUID, body: MaterialStateQuery, identity: Identity,
           service: Service, response: Response) -> MaterialDofPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.dofs(identity, project_id, job_id, body)


@router.post("/material-static-jobs/{job_id}/iterations")
def iterations(project_id: UUID, job_id: UUID, body: MaterialStateQuery, identity: Identity,
           service: Service, response: Response) -> MaterialIterationPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.iterations(identity, project_id, job_id, body)


@router.post("/material-static-jobs/{job_id}/layers")
def layers(project_id: UUID, job_id: UUID, body: MaterialLayerQuery, identity: Identity,
           service: Service, response: Response) -> MaterialLayerPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.layers(identity, project_id, job_id, body)
