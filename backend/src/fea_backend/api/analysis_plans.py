"""Authorized previews and persisted, time-bounded analysis plans."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from fea_backend.api.dependencies.security import current_identity
from fea_backend.application.analysis_plans.service import AnalysisPlanService
from fea_backend.domain.contracts import PlanInput, PlanPreview, SolverCapabilities
from fea_backend.domain.queries import CreatePlanRequest, FrozenPlan
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError

router = APIRouter(prefix="/api/v1/projects/{project_id}")
Identity = Annotated[AuthenticatedIdentity, Depends(current_identity)]


def plan_service(request: Request) -> AnalysisPlanService:
    service = request.app.state.analysis_plans
    if not isinstance(service, AnalysisPlanService):
        raise BackendError("DATABASE_UNAVAILABLE", "Analysis plan service is not configured")
    return service


Service = Annotated[AnalysisPlanService, Depends(plan_service)]


@router.post("/analysis-plans", status_code=201)
def create_plan(
    project_id: UUID,
    body: CreatePlanRequest,
    identity: Identity,
    service: Service,
    response: Response,
) -> FrozenPlan:
    value = service.create(identity, project_id, body.revision_id, body.request)
    response.headers["Location"] = (
        f"/api/v1/projects/{project_id}/analysis-plans/{value.plan.plan_id}"
    )
    response.headers["ETag"] = f'"{value.plan.plan_hash}"'
    response.headers["Cache-Control"] = "private, no-store"
    return value


@router.get("/analysis-plans/{plan_id}")
def get_plan(
    project_id: UUID, plan_id: UUID, identity: Identity, service: Service, response: Response
) -> FrozenPlan:
    value = service.get(identity, project_id, plan_id)
    response.headers["ETag"] = f'"{value.plan.plan_hash}"'
    response.headers["Cache-Control"] = "private, no-store"
    return value


@router.get("/capabilities")
def capabilities(
    project_id: UUID, identity: Identity, service: Service
) -> tuple[SolverCapabilities, ...]:
    return service.capabilities(identity, project_id)


@router.post("/revisions/{revision_id}/analysis-plan-preview")
def preview(
    project_id: UUID,
    revision_id: UUID,
    request: PlanInput,
    identity: Identity,
    service: Service,
) -> PlanPreview:
    # 200 means a review was produced. Only plan!=null and code=PLAN_PREVIEW_READY is feasible.
    return service.preview(identity, project_id, revision_id, request)
