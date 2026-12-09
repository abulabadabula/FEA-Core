"""Flat M06-compatible errors, sanitized validation, stable status codes and server trace IDs."""

from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field
from starlette.exceptions import HTTPException

from fea_backend.domain.models import Contract
from fea_backend.errors import BackendError


class ErrorIssue(Contract):
    pointer: Annotated[str, Field(max_length=512)]
    code: Annotated[str, Field(max_length=128)]
    message: Annotated[str, Field(max_length=512)] = ""
    entity_ids: tuple[Annotated[str, Field(max_length=128)], ...] = ()
    severity: Literal["error", "warning", "info"] = "error"


class ErrorResponse(Contract):
    code: str
    message: str
    trace_id: str
    retryable: bool = False
    issues: tuple[ErrorIssue, ...] = ()


STATUS = {
    "AGENT_UNAVAILABLE": 503,
    "AGENT_STORAGE_UNAVAILABLE": 503,
    "AGENT_SESSION_LIMIT": 409,
    "AGENT_TURN_TOO_LARGE": 413,
    "CLOUD_MODAL_LIMIT": 422,
    "CLOUD_RESOURCE_QUOTA_EXHAUSTED": 429,
    "CLOUD_PROFILE_MISMATCH": 503,
    "CLOUD_ALLOCATION_DENIED": 503,
    "FREE_TIER_QUOTA_EXHAUSTED": 429,
    "FREE_TIER_CAPACITY_REACHED": 429,
    "FREE_TIER_GUARD_UNAVAILABLE": 503,
    "CLOUD_STREAM_DISABLED": 503,
    "MATERIAL_STATIC_RESULT_NOT_READY": 409,
    "DIRECT_HISTORY_RESULT_NOT_READY": 409,
    "UNILATERAL_REVIEW_CONFLICT": 409,
    "UNILATERAL_RESULT_NOT_READY": 409,
    "UNILATERAL_DEFINITION_BUDGET": 413,
    "UNILATERAL_ASSIGNMENT_COVERAGE": 422,
    "UNILATERAL_FREE_ROTATION": 422,
    "UNILATERAL_RESOURCE_LIMIT": 422,
    "UNILATERAL_DOF_LIMIT": 422,
    "UNILATERAL_MECHANISM": 422,
    "UNILATERAL_STATE_CYCLE": 422,
    "UNILATERAL_NONCONVERGENCE": 422,
    "UNILATERAL_QUALITY_FAILED": 422,
    "PDELTA_REVIEW_CONFLICT": 409,
    "PDELTA_RESULT_NOT_READY": 409,
    "PDELTA_RESOURCE_LIMIT": 422,
    "PDELTA_ELEMENT_UNSUPPORTED": 422,
    "PDELTA_CASE_UNSUPPORTED": 422,
    "PDELTA_CASE_SETTINGS_CHANGED": 422,
    "NONLINEAR_CASE_REQUIRES_TYPED_JOB": 422,
    "PDELTA_NONCONVERGENCE": 422,
    "PDELTA_QUALITY_FAILED": 422,
    "HISTORY_REVIEW_CONFLICT": 409,
    "HISTORY_RESULT_NOT_READY": 409,
    "HISTORY_RESOURCE_LIMIT": 422,
    "HISTORY_DEPENDENCY_TOO_LARGE": 413,
    "HISTORY_NO_ACCESSIBLE_MASS": 422,
    "HISTORY_MASS_COVERAGE": 422,
    "HISTORY_TIME_RANGE": 422,
    "HISTORY_FIELD_UNAVAILABLE": 422,
    "SPECTRUM_REVIEW_CONFLICT": 409,
    "SPECTRUM_EXPORT_CONFLICT": 409,
    "SPECTRUM_DEPENDENCY_WAITING": 409,
    "SPECTRUM_DEPENDENCY_FAILED": 409,
    "SPECTRUM_DEPENDENCY_UNAVAILABLE": 409,
    "SPECTRUM_RESULT_NOT_READY": 409,
    "SPECTRUM_NO_ACCESSIBLE_MASS": 422,
    "SPECTRUM_MASS_COVERAGE": 422,
    "SPECTRUM_PERIOD_RANGE": 422,
    "SPECTRUM_REPEATED_ZERO_DAMPING": 422,
    "MASS_DOUBLE_SELF_WEIGHT": 422,
    "MASS_NEGATIVE_PROJECTION": 422,
    "MASS_DENSITY_REQUIRED": 422,
    "MASS_NODE_UNKNOWN": 422,
    "MASS_PATTERN_UNKNOWN": 422,
    "MASS_EMPTY_OR_NONFINITE": 422,
    "MODAL_REFERENCE_MISMATCH": 409,
    "MODAL_CONTEXT_UNAVAILABLE": 422,
    "MODAL_COVERAGE_INSUFFICIENT": 422,
    "PLAN_BUDGET_EXCEEDED": 422,
    "CONNECTION_RESOURCE_LIMIT": 422,
    "MESH_HASH_CONFLICT": 409,
    "MESH_REVISION_MISMATCH": 409,
    "MESH_COMPILER_CONFLICT": 409,
    "MESH_INTEGRITY_INVALID": 409,
    "MESH_ARTIFACT_INVALID": 422,
    "MESH_BINDING_REQUIRED": 422,
    "MESH_SERVICE_UNAVAILABLE": 503,
    "PINNED_MESH_UNAVAILABLE": 503,
    "COMMAND_ID_EXISTS": 409,
    "COMMAND_PRECONDITION_FAILED": 412,
    "TEMPLATE_BASE_CHANGED": 412,
    "AUTH_INVALID": 401,
    "ACTION_FORBIDDEN": 403,
    "CSRF_REJECTED": 403,
    "ORIGIN_REJECTED": 403,
    "PROJECT_ACCESS_DENIED": 404,
    "RESOURCE_NOT_FOUND": 404,
    "PRECONDITION_FAILED": 412,
    "PRECONDITION_REQUIRED": 428,
    "RESOURCE_CONFLICT": 409,
    "IDEMPOTENCY_CONFLICT": 409,
    "PLAN_HASH_CONFLICT": 409,
    "PLAN_EXPIRED": 409,
    "PLAN_LIMITS_CHANGED": 409,
    "JOB_OWNERSHIP_LOST": 409,
    "INPUT_TOO_LARGE": 413,
    "QUERY_TOO_LARGE": 413,
    "ASYNC_QUERY_REQUIRED": 413,
    "QUEUE_BUDGET_EXCEEDED": 429,
    "CLOUD_QUOTA_EXHAUSTED": 429,
    "CLOUD_ANALYSIS_PAUSED": 503,
    "CLOUD_PLAN_UNSUPPORTED": 422,
    "CLOUD_BUSY": 503,
    "STREAM_LIMIT_EXCEEDED": 429,
    "REQUEST_LIMIT_EXCEEDED": 429,
    "ASYNC_EXPORT_UNAVAILABLE": 501,
    "RANGE_NOT_SATISFIABLE": 416,
    "EVENT_CURSOR_INVALID": 400,
    "DB_ACCESS_DENIED": 403,
    "DB_REFERENCE_INVALID": 422,
    "DB_CONSTRAINT_VIOLATION": 422,
    "REVISION_INPUT_INVALID": 422,
    "DUPLICATE_JSON_KEY": 422,
    "NONFINITE_VALUE": 422,
    "UNIT_PROFILE_REQUIRED": 422,
    "UNSUPPORTED_FEATURE": 422,
    "SOLVER_CAPABILITY_UNSUPPORTED": 422,
    "PLAN_CASE_INVALID": 422,
    "SOLVER_REQUEST_UNSUPPORTED": 422,
    "COMPARISON_MODEL_MISMATCH": 422,
}


def status_for(code: str) -> int:
    if code in STATUS:
        return STATUS[code]
    if code.endswith(("_INVALID", "_UNSUPPORTED")):
        return 422
    return 503


def error_response(
    request: Request,
    code: str,
    message: str,
    status: int,
    issues: tuple[ErrorIssue, ...] = (),
) -> JSONResponse:
    request.state.error_code = code
    headers = {"Cache-Control": "private, no-store"}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if status == 429:
        headers["Retry-After"] = "60" if code.startswith("FREE_TIER_") else "5"
    value = ErrorResponse(
        code=code,
        message=message,
        trace_id=getattr(request.state, "trace_id", uuid4().hex),
        retryable=status in {429, 503},
        issues=issues,
    )
    return JSONResponse(value.model_dump(mode="json"), status_code=status, headers=headers)


def install_errors(app: FastAPI) -> None:
    @app.exception_handler(BackendError)
    def backend_error(request: Request, exc: BackendError) -> JSONResponse:
        issues = tuple(
            ErrorIssue(
                pointer=i.pointer[:512],
                code=i.code[:128],
                message=i.message[:512],
                entity_ids=tuple(e[:128] for e in i.entity_ids[:32]),
                severity=i.severity,
            )
            for i in sorted(
                exc.issues, key=lambda issue: {"error": 0, "warning": 1, "info": 2}[issue.severity]
            )[:32]
        ) or ((ErrorIssue(pointer=exc.pointer[:512], code=exc.code[:128]),) if exc.pointer else ())
        return error_response(request, exc.code, exc.message, status_for(exc.code), issues)

    @app.exception_handler(RequestValidationError)
    def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        malformed = any(item["type"] == "json_invalid" for item in errors)
        issues = tuple(
            ErrorIssue(
                pointer=(
                    "/"
                    + "/".join(
                        str(part).replace("~", "~0").replace("/", "~1") for part in item["loc"]
                    )
                )[:512],
                code=str(item["type"])[:128],
            )
            for item in errors[:32]
        )
        return error_response(
            request,
            "JSON_INVALID" if malformed else "REQUEST_SCHEMA_INVALID",
            "Malformed JSON" if malformed else "Request does not match schema",
            400 if malformed else 422,
            issues,
        )

    @app.exception_handler(HTTPException)
    def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return error_response(
            request,
            "RESOURCE_NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR",
            "HTTP request cannot be served",
            exc.status_code,
        )
