"""Distinct modal result routes; shape amplitudes are never static displacements."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from fea_backend.api.jobs import Identity
from fea_backend.api.results import results
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.modal import (
    ModalContext,
    ModalContributionPage,
    ModalContributionQuery,
    ModalOverview,
    ModalReferenceQuery,
    ModalShapePage,
    ModalShapeQuery,
)
from fea_backend.domain.modal_geometry import ModalGeometryOverview
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery, SpectrumDependencyReview
from fea_backend.errors import BackendError

router = APIRouter(prefix="/api/v1/projects/{project_id}")


def modal_queries(request: Request) -> ModalQueries:
    artifacts = request.app.state.artifacts
    if not isinstance(artifacts, ArtifactService):
        raise BackendError("DATABASE_UNAVAILABLE", "Modal queries are not configured")
    return ModalQueries(results(request), artifacts)


Queries = Annotated[ModalQueries, Depends(modal_queries)]


@router.post("/results/{result_id}/spectrum-dependency")
def spectrum_dependency(
    project_id: UUID,
    result_id: UUID,
    body: SpectrumDependencyQuery,
    identity: Identity,
    service: Queries,
    response: Response,
) -> SpectrumDependencyReview:
    response.headers["Cache-Control"] = "private, no-store"
    return service.spectrum_dependency(identity, project_id, result_id, body)


@router.get("/analysis-jobs/{job_id}/modal-result")
def for_job(
    project_id: UUID, job_id: UUID, identity: Identity, service: Queries, response: Response
) -> ModalOverview:
    value = service.results.for_job_any(identity, project_id, job_id)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = (
        f"/api/v1/projects/{project_id}/results/{value.result_id}/modal-summary"
    )
    return service.summary(identity, project_id, value.result_id)


@router.get("/results/{result_id}/modal-summary")
def summary(
    project_id: UUID, result_id: UUID, identity: Identity, service: Queries, response: Response
) -> ModalOverview:
    response.headers["Cache-Control"] = "private, no-store"
    return service.summary(identity, project_id, result_id)


@router.post("/results/{result_id}/modal-shapes")
def shapes(
    project_id: UUID,
    result_id: UUID,
    body: ModalShapeQuery,
    identity: Identity,
    service: Queries,
    response: Response,
) -> ModalShapePage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.shapes(identity, project_id, result_id, body)


@router.get("/results/{result_id}/modal-geometry")
def geometry(
    project_id: UUID, result_id: UUID, identity: Identity, service: Queries, response: Response
) -> ModalGeometryOverview:
    response.headers["Cache-Control"] = "private, no-store"
    return service.geometry(identity, project_id, result_id)


@router.get("/results/{result_id}/modal-context")
def context(
    project_id: UUID, result_id: UUID, identity: Identity, service: Queries, response: Response
) -> ModalContext:
    response.headers["Cache-Control"] = "private, no-store"
    return service.context(identity, project_id, result_id)


@router.post("/results/{result_id}/modal-contributions")
def contributions(
    project_id: UUID,
    result_id: UUID,
    body: ModalContributionQuery,
    identity: Identity,
    service: Queries,
    response: Response,
) -> ModalContributionPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.contributions(identity, project_id, result_id, body)


@router.post("/results/{result_id}/modal-reference")
def verify_reference(
    project_id: UUID,
    result_id: UUID,
    body: ModalReferenceQuery,
    identity: Identity,
    service: Queries,
    response: Response,
) -> ModalContext:
    response.headers["Cache-Control"] = "private, no-store"
    return service.verify_reference(identity, project_id, result_id, body)
