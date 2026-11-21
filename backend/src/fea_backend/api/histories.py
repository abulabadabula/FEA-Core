"""Modal-history review/jobs and bounded signed time queries; no numerical work in HTTP."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response

from fea_backend.api.jobs import Identity, jobs
from fea_backend.api.modal import modal_queries
from fea_backend.application.result_queries.histories import HistoryService
from fea_backend.domain.history_task import (
    HistoryDependencyQuery, HistoryReview, HistorySubmission, HistoryStatus,
    HistorySliceQuery, HistorySlicePage, HistoryMetadata,
)

router = APIRouter(prefix="/api/v1/projects/{project_id}")


def histories(request: Request) -> HistoryService:
    return HistoryService(jobs(request), modal_queries(request))


Service = Annotated[HistoryService, Depends(histories)]


@router.post("/results/{result_id}/history-review")
def review(project_id: UUID, result_id: UUID, body: HistoryDependencyQuery,
           identity: Identity, service: Service, response: Response) -> HistoryReview:
    response.headers["Cache-Control"] = "private, no-store"
    return service.review(identity, project_id, result_id, body)


@router.post("/results/{result_id}/history-jobs", status_code=202)
def submit(project_id: UUID, result_id: UUID, body: HistorySubmission,
           identity: Identity, service: Service, response: Response,
           key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)]) -> HistoryStatus:
    value = service.submit(identity, project_id, result_id, body, key)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = f"/api/v1/projects/{project_id}/history-jobs/{value.job.job_id}"
    return value


@router.get("/history-jobs/{job_id}")
def status(project_id: UUID, job_id: UUID, identity: Identity, service: Service,
           response: Response) -> HistoryStatus:
    response.headers["Cache-Control"] = "private, no-store"
    return service.status(identity, project_id, job_id)


@router.get("/history-jobs/{job_id}/metadata")
def metadata(project_id: UUID, job_id: UUID, identity: Identity, service: Service,
             response: Response) -> HistoryMetadata:
    response.headers["Cache-Control"] = "private, no-store"
    return service.metadata(identity, project_id, job_id)


@router.post("/history-jobs/{job_id}/samples")
def samples(project_id: UUID, job_id: UUID, body: HistorySliceQuery,
            identity: Identity, service: Service, response: Response) -> HistorySlicePage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.samples(identity, project_id, job_id, body)
