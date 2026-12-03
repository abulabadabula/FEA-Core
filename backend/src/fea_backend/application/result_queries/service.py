import hashlib
import json
import re
import time
from collections.abc import Iterator
from itertools import islice
from uuid import UUID

from pydantic import ValidationError

from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.cursors import decode_cursor, encode_cursor
from fea_backend.application.jobs.results import ResultService
from fea_backend.application.result_queries.indexed import IndexedReader, fingerprint, project
from fea_backend.application.result_queries.indexed import matches as row_matches
from fea_backend.domain.contracts import ResultField
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.queries import (
    EnvelopeQuery,
    EnvelopeSlice,
    ResultOverview,
    ResultProvenance,
    ResultQuery,
    ResultSlice,
)
from fea_backend.domain.result_layouts import ResultChunks
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError

MAX_RESPONSE = 524288
MAX_SCAN_BYTES = 2097152
MAX_SCAN_ROWS = 5000
MAX_FIELD_FILE = 67108864


def provenance(result: PublishedResult) -> ResultProvenance:
    return ResultProvenance.model_validate(
        result.header.normalization.model_dump(include=set(ResultProvenance.model_fields))
    )


def static_overview(result: PublishedResult) -> ResultOverview:
    value = ResultOverview(
        timings_ms=result.measurements.timings_ms,
        queue_timing=result.measurements.queue_timing,
        output_transfers=result.measurements.output_transfers,
        result_id=result.result_id,
        job_id=result.job_id,
        revision_id=result.revision_id,
        plan_id=result.plan_id,
        attempt_id=result.attempt_id,
        quality=result.quality,
        created_at=result.created_at,
        summary=result.header.normalization.summary,
        quality_report=result.header.normalization.quality,
        provenance=provenance(result),
    )
    if len(value.model_dump_json().encode()) > MAX_RESPONSE:
        raise BackendError("QUERY_TOO_LARGE", "Use bounded field pages and manifest artifacts")
    return value


def bounded_lines(chunks: Iterator[bytes]) -> Iterator[bytes]:
    buffer = bytearray()
    for chunk in chunks:
        buffer.extend(chunk)
        start = 0
        while (end := buffer.find(b"\n", start)) >= 0:
            if end - start >= 65536:
                raise BackendError("ARTIFACT_CORRUPT", "Normalized field exceeds row limit")
            line = bytes(buffer[start : end + 1])
            start = end + 1
            yield line
        del buffer[:start]
        if len(buffer) > 65536:
            raise BackendError("ARTIFACT_CORRUPT", "Normalized field exceeds row limit")
    if buffer:
        raise BackendError("ARTIFACT_CORRUPT", "Normalized field stream is incomplete")


class ResultQueries:
    def __init__(self, results: ResultService, artifacts: ArtifactService) -> None:
        self.results, self.artifacts = results, artifacts

    def summary(
        self, identity: AuthenticatedIdentity, project_id: UUID, result_id: UUID
    ) -> ResultOverview:
        result = self.results.get(identity, project_id, result_id)
        return static_overview(result)

    def envelope_query(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        result_id: UUID,
        query: EnvelopeQuery,
    ) -> EnvelopeSlice:
        result = self.results.get(identity, project_id, result_id)
        values = result.header.normalization.envelopes
        fingerprint = hashlib.sha256(
            json.dumps(
                query.model_dump(mode="json", exclude={"cursor", "limit"}),
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        metadata = result.header.normalization
        binding = (
            f"envelopes:{result.tenant_id}:{project_id}:{result_id}:"
            f"{metadata.policy_hash}:{metadata.raw_checksum}:{metadata.implementation_hash}:{fingerprint}"
        )
        offset = 0
        if query.cursor is not None:
            decoded = decode_cursor(query.cursor, binding)
            if re.fullmatch(r"0|[1-9][0-9]{0,8}", decoded) is None or int(decoded) > len(values):
                raise BackendError("CURSOR_INVALID", "Invalid envelope cursor position")
            offset = int(decoded)
        rows = []
        position, scanned, size = offset, 0, 2048
        started = time.monotonic()
        for value in islice(values, offset, None):
            if scanned >= MAX_SCAN_ROWS or scanned > 0 and time.monotonic() - started >= 2:
                break
            matches = (
                value.envelope_id == query.envelope_id
                and (query.field is None or value.field == query.field)
                and (not query.entity_ids or value.entity_id in query.entity_ids)
                and (not query.components or value.component in query.components)
            )
            if matches:
                row_size = len(value.model_dump_json().encode()) + 64
                if size + row_size > MAX_RESPONSE - 2048:
                    break
                rows.append(value)
                size += row_size
            scanned += 1
            position += 1
            if len(rows) >= query.limit:
                break
        # Recheck scope at the end of the bounded read, as field queries do.
        self.results.get(identity, project_id, result_id)
        return EnvelopeSlice(
            result_id=result_id,
            quality=result.quality,
            provenance=provenance(result),
            rows=tuple(rows),
            scanned_rows=scanned,
            next_cursor=encode_cursor(binding, str(position)) if position < len(values) else None,
        )

    def query(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        result_id: UUID,
        query: ResultQuery,
    ) -> ResultSlice:
        result = self.results.get(identity, project_id, result_id)
        mesh = result.header.normalization.mesh
        if query.mesh_hash is not None and (mesh is None or mesh.mesh_hash != query.mesh_hash):
            raise BackendError("QUERY_MESH_INVALID", "Query mesh differs from this frozen result")
        if result.fields_encoding == "fea-indexed-npy/1":
            indexed_slice = IndexedReader(self.artifacts, identity, project_id, result).query(
                query,
                provenance(result),
                max_scan_rows=MAX_SCAN_ROWS,
                max_scan_bytes=MAX_SCAN_BYTES,
                max_response=MAX_RESPONSE,
            )
            self.results.get(identity, project_id, result_id)
            return indexed_slice
        reference = result.fields_artifact
        if reference.byte_length > MAX_FIELD_FILE:
            raise BackendError("ASYNC_QUERY_REQUIRED", "Inline field file exceeds scan policy")
        fingerprint = hashlib.sha256(
            json.dumps(
                query.model_dump(mode="json", exclude={"cursor", "limit"}),
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        binding = (
            f"fields:{result.tenant_id}:{project_id}:{result_id}:{reference.checksum}:{fingerprint}"
        )
        offset = 0
        if query.cursor is not None:
            decoded = decode_cursor(query.cursor, binding)
            if re.fullmatch(r"0|[1-9][0-9]{0,12}", decoded) is None:
                raise BackendError("CURSOR_INVALID", "Invalid result cursor position")
            offset = int(decoded)
            if offset > reference.byte_length:
                raise BackendError("CURSOR_INVALID", "Cursor exceeds immutable field file")
        rows: list[ResultField] = []
        scanned, scanned_bytes, position, response_bytes = 0, 0, offset, 2048
        started = time.monotonic()
        try:
            with self.artifacts.open_range(
                identity, project_id, reference.artifact_id, offset=offset
            ) as (descriptor, chunks):
                if descriptor.reference() != reference:
                    raise BackendError("ARTIFACT_CORRUPT", "Result field reference differs")
                started = time.monotonic()  # scan budget starts after verified storage open
                for line in bounded_lines(chunks):
                    if (
                        scanned >= MAX_SCAN_ROWS
                        or scanned_bytes + len(line) > MAX_SCAN_BYTES
                        or scanned > 0
                        and time.monotonic() - started >= 2
                    ):
                        break
                    value = ResultField.model_validate_json(line)
                    scanned += 1
                    scanned_bytes += len(line)
                    if row_matches(value, query):
                        value = project(value, query)
                        size = len(value.model_dump_json().encode()) + 64
                        if response_bytes + size > MAX_RESPONSE - 2048:
                            break  # do not consume the matching row if it did not fit
                        rows.append(value)
                        response_bytes += size
                    position += len(line)
                    if len(rows) >= query.limit:
                        break
        except ValidationError:
            code = "CURSOR_INVALID" if offset else "ARTIFACT_CORRUPT"
            raise BackendError(code, "Invalid normalized field stream or cursor boundary") from None
        self.artifacts.reauthorize(identity, project_id, reference.artifact_id)
        return ResultSlice(
            result_id=result_id,
            quality=result.quality,
            provenance=provenance(result),
            rows=tuple(rows),
            scanned_rows=scanned,
            next_cursor=encode_cursor(binding, str(position))
            if position < reference.byte_length
            else None,
        )

    def query_etag(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        result_id: UUID,
        query: ResultQuery,
        representation: str = "json",
    ) -> str:
        result = self.results.get(identity, project_id, result_id)
        mesh = result.header.normalization.mesh
        if query.mesh_hash is not None and (mesh is None or mesh.mesh_hash != query.mesh_hash):
            raise BackendError("QUERY_MESH_INVALID", "Query mesh differs from this frozen result")
        return (
            'W/"'
            + hashlib.sha256(
                (
                    result.fields_artifact.checksum + representation + fingerprint(query, page=True)
                ).encode()
            ).hexdigest()
            + '"'
        )

    def chunks(
        self, identity: AuthenticatedIdentity, project_id: UUID, result_id: UUID
    ) -> ResultChunks:
        result = self.results.get(identity, project_id, result_id)
        value = IndexedReader(self.artifacts, identity, project_id, result).manifest()
        self.results.get(identity, project_id, result_id)
        return value

    def block(
        self, identity: AuthenticatedIdentity, project_id: UUID, result_id: UUID, number: int
    ) -> tuple[bytes, str]:
        result = self.results.get(identity, project_id, result_id)
        reader = IndexedReader(self.artifacts, identity, project_id, result)
        if not 0 <= number < len(reader.index.blocks):
            raise BackendError("RESOURCE_NOT_FOUND", "Result block does not exist")
        block = reader.index.blocks[number]
        data, _ = reader.block(block)
        self.results.get(identity, project_id, result_id)
        return data, block.checksum
