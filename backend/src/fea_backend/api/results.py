from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi import Path as APIPath

from fea_backend.api.jobs import Identity
from fea_backend.application.jobs.results import ResultService
from fea_backend.application.result_queries.codec import (
    BINARY_MEDIA,
    MAX_PAGE_BYTES,
    MAX_PAGE_ROWS,
    checksum,
    encode_rows,
)
from fea_backend.application.result_queries.exports import ResultExports
from fea_backend.application.result_queries.modal import modal_overview
from fea_backend.application.result_queries.service import ResultQueries, static_overview
from fea_backend.domain.contracts import ResultManifest
from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.exports import ExportStatus
from fea_backend.domain.queries import (
    EnvelopeQuery,
    EnvelopeSlice,
    ExportRequest,
    ResultDescriptor,
    ResultOverview,
    ResultPresentation,
    ResultQuery,
    ResultSlice,
)
from fea_backend.domain.result_layouts import ResultChunks
from fea_backend.errors import BackendError

router = APIRouter(prefix="/api/v1/projects/{project_id}")


def results(request: Request) -> ResultService:
    service = request.app.state.results
    if not isinstance(service, ResultService):
        raise BackendError("DATABASE_UNAVAILABLE", "Result service is not configured")
    return service


def queries(request: Request) -> ResultQueries:
    service = request.app.state.result_queries
    if not isinstance(service, ResultQueries):
        raise BackendError("DATABASE_UNAVAILABLE", "Result queries are not configured")
    return service


Results = Annotated[ResultService, Depends(results)]
Queries = Annotated[ResultQueries, Depends(queries)]


def exports(request: Request) -> ResultExports:
    service = request.app.state.result_exports
    if not isinstance(service, ResultExports):
        raise BackendError("DATABASE_UNAVAILABLE", "Result exports are not configured")
    return service


Exports = Annotated[ResultExports, Depends(exports)]


def wants_binary(value: str) -> bool:
    """Select the explicit binary representation without mistaking q=0.5 for zero."""
    if len(value) > 1024:
        return False
    weights = {BINARY_MEDIA: 0.0, "application/json": 0.0}
    for item in value.split(","):
        parts = [part.strip() for part in item.split(";")]
        if parts[0] not in weights:
            continue
        quality = 1.0
        try:
            for parameter in parts[1:]:
                if parameter.startswith("q="):
                    quality = float(parameter[2:])
        except ValueError:
            quality = 0.0
        if 0 < quality <= 1:
            weights[parts[0]] = quality
    return weights[BINARY_MEDIA] > 0 and weights[BINARY_MEDIA] >= weights["application/json"]


@router.delete("/results/{result_id}", status_code=204)
def delete_result(
    project_id: UUID, result_id: UUID, identity: Identity, service: Results
) -> Response:
    service.delete(identity, project_id, result_id)
    return Response(status_code=204)


@router.get("/analysis-jobs/{job_id}/result")
def for_job(
    project_id: UUID,
    job_id: UUID,
    identity: Identity,
    service: Results,
    query_service: Queries,
    response: Response,
) -> ResultOverview:
    value = service.for_job(identity, project_id, job_id)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = (
        f"/api/v1/projects/{project_id}/results/{value.result_id}/summary"
    )
    return query_service.summary(identity, project_id, value.result_id)


@router.get("/analysis-jobs/{job_id}/result-descriptor")
def result_descriptor(
    project_id: UUID, job_id: UUID, identity: Identity, service: Results, response: Response
) -> ResultDescriptor:
    value = service.for_job_any(identity, project_id, job_id)
    response.headers["Cache-Control"] = "private, no-store"
    return ResultDescriptor(
        result_id=value.result_id,
        job_id=value.job_id,
        revision_id=value.revision_id,
        plan_id=value.plan_id,
        attempt_id=value.attempt_id,
        analysis="modal" if isinstance(value, PublishedModalResult) else "linear_static",
    )


@router.get("/analysis-result-descriptors")
def result_descriptors(
    project_id: UUID,
    identity: Identity,
    service: Results,
    response: Response,
    job_ids: Annotated[tuple[UUID, ...], Query(alias="job_id", min_length=1, max_length=100)],
) -> tuple[ResultDescriptor, ...]:
    response.headers["Cache-Control"] = "private, no-store"
    return service.descriptors_for_jobs(identity, project_id, job_ids)


@router.get("/analysis-result-presentations")
def result_presentations(
    project_id: UUID,
    revision_id: UUID,
    identity: Identity,
    service: Results,
    response: Response,
    job_ids: Annotated[tuple[UUID, ...], Query(alias="job_id", min_length=1, max_length=5)],
) -> tuple[ResultPresentation, ...]:
    values = service.for_jobs(identity, project_id, revision_id, job_ids)
    presentations = tuple(
        ResultPresentation(
            overview=(
                modal_overview(value) if isinstance(value, PublishedModalResult)
                else static_overview(value)
            ),
            manifest=value.manifest,
        )
        for value in values
    )
    if sum(len(item.model_dump_json().encode()) for item in presentations) > 1048576 - 16:
        raise BackendError("QUERY_TOO_LARGE", "Read fewer result presentations per request")
    response.headers["Cache-Control"] = "private, no-store"
    return presentations


@router.get("/results/{result_id}/summary")
def summary(
    project_id: UUID, result_id: UUID, identity: Identity, service: Queries, response: Response
) -> ResultOverview:
    response.headers["Cache-Control"] = "private, no-store"
    return service.summary(identity, project_id, result_id)


@router.get("/results/{result_id}/manifest")
def manifest(
    project_id: UUID, result_id: UUID, identity: Identity, service: Results, response: Response
) -> ResultManifest:
    result = service.get_any(identity, project_id, result_id)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["ETag"] = f'"{result.manifest_artifact.checksum}"'
    return result.manifest


@router.post(
    "/results/{result_id}/queries",
    response_model=ResultSlice,
    responses={
        200: {"content": {BINARY_MEDIA: {"schema": {"type": "string", "format": "binary"}}}},
        304: {"description": "Authorized immutable query cache validation"},
    },
)
def query(
    project_id: UUID,
    result_id: UUID,
    body: ResultQuery,
    identity: Identity,
    service: Queries,
    response: Response,
    request: Request,
) -> ResultSlice | Response:
    response.headers["Cache-Control"] = "private, no-store"
    binary = wants_binary(request.headers.get("Accept", ""))
    etag = service.query_etag(identity, project_id, result_id, body, "npy" if binary else "json")
    headers = {
        "Cache-Control": "private, no-store",
        "ETag": etag,
        "Vary": "Authorization, Accept, Origin",
        "X-Content-Type-Options": "nosniff",
    }
    if request.headers.get("If-None-Match") == etag:
        return Response(status_code=304, headers=headers)
    value = service.query(identity, project_id, result_id, body)
    if binary:
        data = encode_rows(
            value.rows,
            page=value.model_dump(mode="json", exclude={"rows"}),
            maximum=MAX_PAGE_BYTES,
            max_rows=MAX_PAGE_ROWS,
        )
        headers["X-Content-SHA256"] = checksum(data)
        return Response(data, media_type=BINARY_MEDIA, headers=headers)
    response.headers.update(headers)
    return value


@router.get("/results/{result_id}/chunks")
def chunks(
    project_id: UUID, result_id: UUID, identity: Identity, service: Queries, response: Response
) -> ResultChunks:
    response.headers["Cache-Control"] = "private, no-store"
    return service.chunks(identity, project_id, result_id)


@router.get(
    "/results/{result_id}/chunks/{block_number}",
    response_class=Response,
    responses={
        200: {"content": {BINARY_MEDIA: {"schema": {"type": "string", "format": "binary"}}}}
    },
)
def chunk(
    project_id: UUID,
    result_id: UUID,
    block_number: Annotated[int, APIPath(ge=0, le=8191)],
    identity: Identity,
    service: Queries,
) -> Response:
    data, digest = service.block(identity, project_id, result_id, block_number)
    return Response(
        data,
        media_type=BINARY_MEDIA,
        headers={
            "Cache-Control": "private, no-store",
            "ETag": '"' + digest + '"',
            "X-Content-SHA256": digest,
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/results/{result_id}/envelope-queries")
def envelope_query(
    project_id: UUID,
    result_id: UUID,
    body: EnvelopeQuery,
    identity: Identity,
    service: Queries,
    response: Response,
) -> EnvelopeSlice:
    response.headers["Cache-Control"] = "private, no-store"
    return service.envelope_query(identity, project_id, result_id, body)


@router.post("/results/{result_id}/exports", status_code=202)
def export(
    project_id: UUID,
    result_id: UUID,
    body: ExportRequest,
    identity: Identity,
    service: Exports,
    response: Response,
    key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
) -> ExportStatus:
    value = service.submit(identity, project_id, result_id, body, key)
    response.headers["Location"] = f"/api/v1/projects/{project_id}/export-jobs/{value.job.job_id}"
    response.headers["Cache-Control"] = "private, no-store"
    return value


@router.get("/export-jobs/{job_id}")
def export_status(
    project_id: UUID, job_id: UUID, identity: Identity, service: Exports, response: Response
) -> ExportStatus:
    response.headers["Cache-Control"] = "private, no-store"
    return service.status(identity, project_id, job_id)
