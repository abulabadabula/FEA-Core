"""Project calculator snapshots. Numerical evaluation stays in the browser."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Path, Query, Response

from fea_backend.api.models import Identity, Projects
from fea_backend.application.projects import tool_checks
from fea_backend.domain.tool_checks import ToolCheck, ToolCheckInput, ToolCheckPage

router = APIRouter(prefix="/api/v1/projects/{project_id}/tool-checks")
CheckNumber = Annotated[int, Path(gt=0, le=2_147_483_647)]


@router.get("")
def history(
    project_id: UUID,
    identity: Identity,
    service: Projects,
    response: Response,
    before: Annotated[int | None, Query(gt=0, le=2_147_483_647)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
) -> ToolCheckPage:
    response.headers["Cache-Control"] = "private, no-store"
    return tool_checks.list_checks(service, identity, project_id, limit, before)


@router.get("/{number}")
def check(
    project_id: UUID,
    number: CheckNumber,
    identity: Identity,
    service: Projects,
    response: Response,
) -> ToolCheck:
    response.headers["Cache-Control"] = "private, no-store"
    return tool_checks.get_check(service, identity, project_id, number)


@router.post("", status_code=201)
def save(
    project_id: UUID,
    body: ToolCheckInput,
    identity: Identity,
    service: Projects,
    response: Response,
    request_id: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> ToolCheck:
    result = tool_checks.create_check(service, identity, project_id, body, request_id)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = f"/api/v1/projects/{project_id}/tool-checks/{result.number}"
    return result
