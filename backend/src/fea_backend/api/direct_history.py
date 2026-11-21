"""Direct-history review, durable jobs and trusted indexed state/channel queries."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response

from fea_backend.api.jobs import Identity, jobs
from fea_backend.api.modal import modal_queries
from fea_backend.application.result_queries.direct_history import DirectService
from fea_backend.domain.direct_history_task import (
    DirectRequest, DirectReview, DirectSubmission, DirectStatus, DirectMetadata,
    DirectChannelQuery, DirectChannelPage, DirectPeakQuery, DirectPeak, DirectHingeQuery, DirectHingePage, DirectMotionQuery, DirectMotionPage,
)

router = APIRouter(prefix="/api/v1/projects/{project_id}")


def direct_history(request: Request) -> DirectService:
    return DirectService(jobs(request), modal_queries(request).artifacts)


Service = Annotated[DirectService, Depends(direct_history)]


@router.post("/analysis-plans/{plan_id}/direct-history-review")
def review(project_id: UUID, plan_id: UUID, body: DirectRequest, identity: Identity,
           service: Service, response: Response) -> DirectReview:
    response.headers["Cache-Control"] = "private, no-store"
    return service.review(identity, project_id, plan_id, body)


@router.post("/analysis-plans/{plan_id}/direct-history-jobs", status_code=202)
def submit(project_id: UUID, plan_id: UUID, body: DirectSubmission, identity: Identity,
           service: Service, response: Response,
           key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)]) -> DirectStatus:
    value = service.submit(identity, project_id, plan_id, body, key)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = f"/api/v1/projects/{project_id}/direct-history-jobs/{value.job.job_id}"
    return value


@router.get("/direct-history-jobs/{job_id}")
def status(project_id: UUID, job_id: UUID, identity: Identity, service: Service,
           response: Response) -> DirectStatus:
    response.headers["Cache-Control"] = "private, no-store"
    return service.status(identity, project_id, job_id)


@router.get("/direct-history-jobs/{job_id}/metadata")
def metadata(project_id: UUID, job_id: UUID, identity: Identity, service: Service,
             response: Response) -> DirectMetadata:
    response.headers["Cache-Control"] = "private, no-store"
    return service.metadata(identity, project_id, job_id)


@router.post("/direct-history-jobs/{job_id}/channel")
def channel(project_id: UUID, job_id: UUID, body: DirectChannelQuery, identity: Identity,
           service: Service, response: Response) -> DirectChannelPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.channel(identity, project_id, job_id, body)


@router.post("/direct-history-jobs/{job_id}/peak")
def peak(project_id: UUID, job_id: UUID, body: DirectPeakQuery, identity: Identity,
           service: Service, response: Response) -> DirectPeak:
    response.headers["Cache-Control"] = "private, no-store"
    return service.peak(identity, project_id, job_id, body)


@router.post("/direct-history-jobs/{job_id}/hinges")
def hinges(project_id: UUID, job_id: UUID, body: DirectHingeQuery, identity: Identity,
           service: Service, response: Response) -> DirectHingePage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.hinges(identity, project_id, job_id, body)


@router.post("/direct-history-jobs/{job_id}/motion")
def motion(project_id: UUID, job_id: UUID, body: DirectMotionQuery, identity: Identity,
           service: Service, response: Response) -> DirectMotionPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.motion(identity, project_id, job_id, body)
