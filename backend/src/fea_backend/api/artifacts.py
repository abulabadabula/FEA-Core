"""Private bounded downloads. Open/verify before headers; fresh authorization per chunk."""

import re
import time
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from anyio import to_thread
from fastapi import APIRouter, Depends, Header, Request, Response

from fea_backend.api.error_mapping import error_response
from fea_backend.api.jobs import Identity
from fea_backend.api.limits import LimitedStream
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.errors import BackendError

router = APIRouter(prefix="/api/v1/projects/{project_id}/artifacts")


def artifacts(request: Request) -> ArtifactService:
    service = request.app.state.artifacts
    if not isinstance(service, ArtifactService):
        raise BackendError("DATABASE_UNAVAILABLE", "Artifact service is not configured")
    return service


Artifacts = Annotated[ArtifactService, Depends(artifacts)]


def parse_range(value: str | None, total: int) -> tuple[int, int, int]:
    if value is None:
        return 0, total, 200
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", value)
    if match is None or not any(match.groups()) or total == 0:
        raise BackendError("RANGE_NOT_SATISFIABLE", "A satisfiable single byte range is required")
    start, end = match.groups()
    if not start:
        count = int(end)
        if count == 0:
            raise BackendError("RANGE_NOT_SATISFIABLE", "Empty suffix range")
        offset = max(0, total - count)
        return offset, total - offset, 206
    offset, last = int(start), min(total - 1, int(end)) if end else total - 1
    if offset >= total or last < offset:
        raise BackendError("RANGE_NOT_SATISFIABLE", "Byte range lies outside the object")
    return offset, last - offset + 1, 206


@router.get("/{artifact_id}")
def metadata(
    project_id: UUID, artifact_id: UUID, identity: Identity, service: Artifacts, response: Response
) -> ArtifactDescriptor:
    response.headers["Cache-Control"] = "private, no-store"
    return service.head(identity, project_id, artifact_id)


@router.head(
    "/{artifact_id}/download",
    response_model=None,
    response_class=Response,
    operation_id="headArtifact",
)
@router.get(
    "/{artifact_id}/download",
    operation_id="downloadArtifact",
    response_class=Response,
    response_model=None,
    responses={
        200: {
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            }
        },
        206: {"description": "Single byte range"},
        304: {"description": "Authorized conditional request"},
        416: {"description": "Unsatisfiable range"},
    },
)
def download(
    project_id: UUID,
    artifact_id: UUID,
    request: Request,
    identity: Identity,
    service: Artifacts,
    range_header: Annotated[str | None, Header(alias="Range", max_length=128)] = None,
    if_range: Annotated[str | None, Header(alias="If-Range", max_length=128)] = None,
    if_none_match: Annotated[str | None, Header(alias="If-None-Match", max_length=128)] = None,
) -> Response:
    descriptor = service.head(identity, project_id, artifact_id)
    assert descriptor.byte_length is not None and descriptor.checksum is not None
    etag = f'"{descriptor.checksum}"'
    headers = {
        "ETag": etag,
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
        "Vary": "Authorization, Cookie, Origin",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f'attachment; filename="artifact-{artifact_id}.{descriptor.format}"',
    }
    if if_none_match in {etag, "*"}:
        return Response(status_code=304, headers=headers)
    if if_range is not None and if_range != etag:
        range_header = None
    try:
        offset, length, status = parse_range(range_header, descriptor.byte_length)
    except BackendError as exc:
        response = error_response(request, exc.code, exc.message, 416)
        response.headers["Content-Range"] = f"bytes */{descriptor.byte_length}"
        return response
    headers["Content-Length"] = str(length)
    if status == 206:
        headers["Content-Range"] = f"bytes {offset}-{offset + length - 1}/{descriptor.byte_length}"
    if request.method == "HEAD":
        return Response(status_code=status, headers=headers, media_type=descriptor.media_type)
    slot = request.app.state.stream_gate.acquire(identity.principal_id)
    context = service.open_range(identity, project_id, artifact_id, offset=offset, length=length)
    try:
        actual, chunks = context.__enter__()
        if actual.reference() != descriptor.reference():
            raise BackendError("ARTIFACT_CORRUPT", "Artifact changed before download")
    except BaseException:
        context.__exit__(None, None, None)
        slot.release()
        raise
    started = time.monotonic()

    async def stream() -> AsyncIterator[bytes]:
        while True:
            if time.monotonic() - started > 300:
                raise BackendError("STREAM_EXPIRED", "Reconnect with a fresh byte range")
            await to_thread.run_sync(service.reauthorize, identity, project_id, artifact_id)
            chunk = await to_thread.run_sync(lambda: next(chunks, None))
            if chunk is None:
                return
            yield chunk

    def close() -> None:
        context.__exit__(None, None, None)

    download_response = LimitedStream(
        stream(), status_code=status, headers=headers, media_type=descriptor.media_type
    )
    download_response.slot = slot
    download_response.close_callback = close
    return download_response
