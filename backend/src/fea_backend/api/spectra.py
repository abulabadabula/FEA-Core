"""Spectrum task endpoints; HTTP handlers never run numerical work."""

from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response

from fea_backend.api.artifacts import download as download_artifact
from fea_backend.api.jobs import Identity, jobs
from fea_backend.api.limits import LimitedStream
from fea_backend.api.modal import modal_queries
from fea_backend.application.result_queries.spectra import SpectrumService
from fea_backend.application.result_queries.spectrum_exports import SpectrumExports
from fea_backend.application.result_queries.spectrum_waiting import SpectrumWaiting
from fea_backend.domain.spectrum_exchange import (
    EXCHANGE_SUFFIX,
    SpectrumExchange,
    SpectrumExportMetadata,
    exchange_prefix,
)
from fea_backend.domain.spectrum_exports import SpectrumCSVRequest, SpectrumExportStatus
from fea_backend.domain.spectrum_queries import (
    SpectrumPeakPage,
    SpectrumPeakQuery,
    SpectrumStatus,
    SpectrumSubmission,
)
from fea_backend.domain.spectrum_waiting import SpectrumWaitingStatus, SpectrumWaitingSubmission
from fea_backend.errors import BackendError

router = APIRouter(prefix="/api/v1/projects/{project_id}")


def spectra(request: Request) -> SpectrumService:
    return SpectrumService(jobs(request), modal_queries(request))


Service = Annotated[SpectrumService, Depends(spectra)]


@router.post("/results/{result_id}/spectrum-jobs", status_code=202)
def submit(
    project_id: UUID,
    result_id: UUID,
    body: SpectrumSubmission,
    identity: Identity,
    service: Service,
    response: Response,
    key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
) -> SpectrumStatus:
    value = service.submit(identity, project_id, result_id, body, key)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = f"/api/v1/projects/{project_id}/spectrum-jobs/{value.job.job_id}"
    return value


@router.get("/spectrum-jobs/{job_id}")
def status(
    project_id: UUID, job_id: UUID, identity: Identity, service: Service, response: Response
) -> SpectrumStatus:
    response.headers["Cache-Control"] = "private, no-store"
    return service.status(identity, project_id, job_id)


@router.post("/spectrum-jobs/{job_id}/peaks")
def peaks(
    project_id: UUID,
    job_id: UUID,
    body: SpectrumPeakQuery,
    identity: Identity,
    service: Service,
    response: Response,
) -> SpectrumPeakPage:
    response.headers["Cache-Control"] = "private, no-store"
    return service.peaks(identity, project_id, job_id, body)


@router.get("/spectrum-jobs/{job_id}/export-metadata")
def export_metadata(
    project_id: UUID, job_id: UUID, identity: Identity, service: Service, response: Response
) -> SpectrumExportMetadata:
    response.headers["Cache-Control"] = "private, no-store"
    return service.export_metadata(identity, project_id, job_id)


@router.get(
    "/spectrum-jobs/{job_id}/exchange",
    response_class=Response,
    response_model=SpectrumExchange,
    responses={
        200: {
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/SpectrumExchange"}}
            }
        }
    },
)
def exchange(
    project_id: UUID, job_id: UUID, request: Request, identity: Identity, service: Service
) -> Response:
    metadata = service.export_metadata(identity, project_id, job_id)
    if request.headers.get("Range") is not None:
        raise BackendError("QUERY_INVALID", "Exchange requires a complete download")
    output = metadata.source.output
    assert output is not None
    prefix = exchange_prefix(metadata)
    # Existing download owns verification-before-headers, stream admission, per-chunk
    # authorization/deadline, and release on disconnect/error. Preserve that lifecycle.
    response = download_artifact(
        project_id,
        output.artifact.artifact_id,
        request,
        identity,
        service.modal.artifacts,
        range_header=None,
        if_range=None,
        if_none_match=None,
    )
    assert isinstance(response, LimitedStream)
    original = response.body_iterator

    async def framed() -> AsyncIterator[bytes]:
        yield prefix
        async for chunk in original:
            if not isinstance(chunk, bytes):
                raise BackendError("ARTIFACT_CORRUPT", "Invalid receipt bytes")
            yield chunk
        yield EXCHANGE_SUFFIX

    response.body_iterator = framed()
    response.headers["Content-Length"] = str(
        len(prefix) + output.artifact.byte_length + len(EXCHANGE_SUFFIX)
    )
    response.headers["Accept-Ranges"] = "none"
    response.headers["Content-Disposition"] = f'attachment; filename="spectrum-{job_id}.json"'
    if "ETag" in response.headers:
        del response.headers["ETag"]
    return response


@router.post("/spectrum-jobs/{job_id}/exports", status_code=202)
def submit_csv(
    project_id: UUID,
    job_id: UUID,
    body: SpectrumCSVRequest,
    identity: Identity,
    service: Service,
    response: Response,
    key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
) -> SpectrumExportStatus:
    value = SpectrumExports(service).submit(identity, project_id, job_id, body, key)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = (
        f"/api/v1/projects/{project_id}/spectrum-exports/{value.job.job_id}"
    )
    return value


@router.get("/spectrum-exports/{job_id}")
def csv_status(
    project_id: UUID, job_id: UUID, identity: Identity, service: Service, response: Response
) -> SpectrumExportStatus:
    response.headers["Cache-Control"] = "private, no-store"
    return SpectrumExports(service).status(identity, project_id, job_id)


@router.post("/analysis-jobs/{parent_id}/spectrum-dependencies", status_code=202)
def submit_waiting(
    project_id: UUID,
    parent_id: UUID,
    body: SpectrumWaitingSubmission,
    identity: Identity,
    service: Service,
    response: Response,
    key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
) -> SpectrumWaitingStatus:
    value = SpectrumWaiting(service).submit(identity, project_id, parent_id, body, key)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = (
        f"/api/v1/projects/{project_id}/spectrum-dependencies/{value.job.job_id}"
    )
    return value


@router.get("/spectrum-dependencies/{job_id}")
def waiting_status(
    project_id: UUID,
    job_id: UUID,
    identity: Identity,
    service: Service,
    response: Response,
) -> SpectrumWaitingStatus:
    response.headers["Cache-Control"] = "private, no-store"
    return SpectrumWaiting(service).status(identity, project_id, job_id)
