"""Validate/compile one authorized persisted revision; no solver/job side effects."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from fea_backend.api.dependencies.security import current_identity
from fea_backend.application.models.preprocessing import RevisionPreprocessor
from fea_backend.domain.compilation import CompileSettings, ValidationReport
from fea_backend.domain.connections import ConnectionCheckResult, ConnectionCheckSettings
from fea_backend.domain.contracts import CompilationResult
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError

router = APIRouter(prefix="/api/v1/projects/{project_id}/revisions/{revision_id}")
Identity = Annotated[AuthenticatedIdentity, Depends(current_identity)]


def preprocessing(request: Request) -> RevisionPreprocessor:
    service = request.app.state.preprocessing
    if not isinstance(service, RevisionPreprocessor):
        raise BackendError("DATABASE_UNAVAILABLE", "Revision preprocessor is not configured")
    return service


Service = Annotated[RevisionPreprocessor, Depends(preprocessing)]


@router.post("/validation")
def validate_revision(
    project_id: UUID,
    revision_id: UUID,
    settings: CompileSettings,
    identity: Identity,
    service: Service,
) -> ValidationReport:
    return service.validate(identity, project_id, revision_id, settings)


@router.post(
    "/compilation",
    response_model=CompilationResult,
    responses={
        422: {
            "description": "Compilation diagnostics or invalid request settings",
            "content": {
                "application/json": {
                    "schema": {
                        "anyOf": [
                            {"$ref": "#/components/schemas/CompilationResult"},
                            {"$ref": "#/components/schemas/HTTPValidationError"},
                        ]
                    }
                }
            },
        }
    },
)
def compile_revision(
    project_id: UUID,
    revision_id: UUID,
    settings: CompileSettings,
    identity: Identity,
    service: Service,
) -> JSONResponse:
    result = service.compile(identity, project_id, revision_id, settings)
    return JSONResponse(
        result.model_dump(mode="json"),
        status_code=200 if result.model else 422,
        headers={"ETag": f'"{result.model.compiled_hash}"'} if result.model else {},
    )


@router.post("/connection-check")
def connection_check(
    project_id: UUID,
    revision_id: UUID,
    settings: ConnectionCheckSettings,
    identity: Identity,
    service: Service,
    response: Response,
) -> ConnectionCheckResult:
    result = service.connections(identity, project_id, revision_id, settings)
    response.headers["ETag"] = '"' + result.report_hash + '"'
    response.headers["Cache-Control"] = "private, no-store"
    return result
