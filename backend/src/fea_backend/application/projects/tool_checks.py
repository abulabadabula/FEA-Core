"""Authorization and transaction boundaries for project checks."""

import json
from uuid import UUID

from fea_backend.application.projects.service import ProjectService
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.tool_checks import ToolCheck, ToolCheckInput, ToolCheckPage
from fea_backend.errors import BackendError


def list_checks(
    service: ProjectService,
    identity: AuthenticatedIdentity,
    project_id: UUID,
    limit: int,
    before: int | None,
) -> ToolCheckPage:
    principal, scope = service.authorization.require(identity, project_id, "model:read")
    with service.work(scope) as uow:
        project = uow.projects.get()
        checks = uow.tool_checks.list(limit + 1, before)
    items = checks[:limit]
    return ToolCheckPage(
        project_id=project_id,
        project_name=project.name,
        can_create="analysis:submit" in principal.scopes,
        items=items,
        next_before=items[-1].number if len(checks) > limit else None,
    )


def get_check(
    service: ProjectService,
    identity: AuthenticatedIdentity,
    project_id: UUID,
    number: int,
) -> ToolCheck:
    _, scope = service.authorization.require(identity, project_id, "model:read")
    with service.work(scope) as uow:
        return uow.tool_checks.get(number)


def create_check(
    service: ProjectService,
    identity: AuthenticatedIdentity,
    project_id: UUID,
    body: ToolCheckInput,
    request_id: UUID,
) -> ToolCheck:
    principal, scope = service.authorization.require(identity, project_id, "analysis:submit")
    if "model:read" not in principal.scopes:
        raise BackendError("ACTION_FORBIDDEN", "Project read permission is required")
    try:
        inputs = json.dumps(body.inputs, ensure_ascii=False, allow_nan=False).encode("utf-8")
        body.target_reference.encode("utf-8")
        if b"\\u0000" in inputs.replace(b"\\\\", b"") or "\x00" in body.target_reference:
            raise ValueError("Null character")
    except (ValueError, RecursionError):
        raise BackendError("QUERY_INVALID", "Check inputs must be finite UTF-8 JSON") from None
    if len(inputs) > 65536:
        raise BackendError("INPUT_TOO_LARGE", "Check inputs must be at most 64 KiB")
    with service.work(scope) as uow:
        result = uow.tool_checks.create(body, request_id)
        uow.commit()
        return result
