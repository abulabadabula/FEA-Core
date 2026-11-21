"""Checksum-bound indexed access, independent of HTTP and numerical execution."""

import hashlib
import json
import re
import time
from uuid import UUID

from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.cursors import decode_cursor, encode_cursor
from fea_backend.application.result_queries.codec import (
    MAX_PAGE_BYTES,
    decode_rows,
    describe,
    read_index,
)
from fea_backend.domain.contracts import ResultField
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.queries import ResultProvenance, ResultQuery, ResultSlice
from fea_backend.domain.result_layouts import FieldBlock, ResultChunks
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError


def fingerprint(query: ResultQuery, *, page: bool = False) -> str:
    return hashlib.sha256(
        json.dumps(
            query.model_dump(mode="json", exclude=set() if page else {"cursor", "limit"}),
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def matches(row: ResultField, query: ResultQuery) -> bool:
    return (
        row.field == query.field
        and (not query.case_ids or row.case_id in query.case_ids)
        and (not query.entity_ids or row.entity_id in query.entity_ids)
        and (not query.analysis_entity_ids or row.analysis_entity_id in query.analysis_entity_ids)
        and (not query.mesh_cell_ids or row.mesh_cell_id in query.mesh_cell_ids)
        and (not query.point_indices or row.point_index in query.point_indices)
        and (
            query.station_min is None
            or row.station is not None
            and row.station >= query.station_min
        )
        and (
            query.station_max is None
            or row.station is not None
            and row.station <= query.station_max
        )
        and (
            query.coordinate_min is None
            or row.coordinates is not None
            and all(v >= lo for v, lo in zip(row.coordinates, query.coordinate_min, strict=True))
        )
        and (
            query.coordinate_max is None
            or row.coordinates is not None
            and all(v <= hi for v, hi in zip(row.coordinates, query.coordinate_max, strict=True))
        )
    )


def project(row: ResultField, query: ResultQuery) -> ResultField:
    if not query.components:
        return row
    if any(c not in row.component_names for c in query.components):
        raise BackendError("QUERY_COMPONENT_INVALID", "Component not present in requested field")
    indices = [row.component_names.index(c) for c in query.components]
    return ResultField.model_validate(
        {
            **row.model_dump(),
            "component_names": query.components,
            "components": tuple(row.components[i] for i in indices),
            "availability": tuple(row.availability[i] for i in indices),
        }
    )


def may_match(block: FieldBlock, query: ResultQuery) -> bool:
    for requested, indexed in (
        (query.case_ids, block.case_ids),
        (query.entity_ids, block.entity_ids),
        (query.analysis_entity_ids, block.analysis_entity_ids),
        (query.mesh_cell_ids, block.mesh_cell_ids),
    ):
        if requested and not set(requested).intersection(indexed):
            return False
    if query.field not in block.fields:
        return False
    if query.station_min is not None and (
        block.station_max is None or block.station_max < query.station_min
    ):
        return False
    if query.station_max is not None and (
        block.station_min is None or block.station_min > query.station_max
    ):
        return False
    if query.point_indices:
        lower, upper = block.point_min, block.point_max
        if (
            lower is None
            or upper is None
            or not any(lower <= p <= upper for p in query.point_indices)
        ):
            return False
    if query.coordinate_min is not None and (
        block.coordinate_max is None
        or any(v < lo for v, lo in zip(block.coordinate_max, query.coordinate_min, strict=True))
    ):
        return False
    if query.coordinate_max is not None and (
        block.coordinate_min is None
        or any(v > hi for v, hi in zip(block.coordinate_min, query.coordinate_max, strict=True))
    ):
        return False
    return True


class IndexedReader:
    def __init__(
        self,
        artifacts: ArtifactService,
        identity: AuthenticatedIdentity,
        project: UUID,
        result: PublishedResult,
    ) -> None:
        self.artifacts, self.identity, self.project, self.result = (
            artifacts,
            identity,
            project,
            result,
        )
        reference = result.header.fields_index
        if result.fields_encoding != "fea-indexed-npy/1" or reference is None:
            raise BackendError(
                "RESULT_LAYOUT_UNSUPPORTED", "Legacy results have no block directory"
            )
        self.index = read_index(
            self.read, reference, result.header.field_rows, result.fields_artifact.byte_length
        )
        mesh = result.header.normalization.mesh
        if (
            self.index.result_id,
            self.index.revision_id,
            self.index.plan_id,
            self.index.attempt_id,
            self.index.compiled_hash,
            self.index.mesh_hash,
        ) != (
            result.result_id,
            result.revision_id,
            result.plan_id,
            result.attempt_id,
            result.header.normalization.compiled_hash,
            mesh.mesh_hash if mesh else None,
        ):
            raise BackendError("ARTIFACT_CORRUPT", "Result directory provenance differs")

    def read(self, offset: int, length: int, expected: str) -> bytes:
        return self.artifacts.read_result_range(
            self.identity,
            self.project,
            self.result.fields_artifact,
            offset=offset,
            length=length,
            checksum=expected,
        )

    def block(self, block: FieldBlock) -> tuple[bytes, tuple[ResultField, ...]]:
        data = self.read(block.offset, block.byte_length, block.checksum)
        rows, page = decode_rows(data)
        if page is not None or describe(rows, block.offset, block.row_start, data) != block:
            raise BackendError("ARTIFACT_CORRUPT", "Result block index differs")
        return data, rows

    def manifest(self) -> ResultChunks:
        assert self.result.header.fields_index is not None
        return ResultChunks(
            artifact=self.result.fields_artifact,
            directory=self.result.header.fields_index,
            index=self.index,
        )

    def query(
        self,
        query: ResultQuery,
        provenance: ResultProvenance,
        *,
        max_scan_rows: int = 5000,
        max_scan_bytes: int = 2097152,
        max_response: int = MAX_PAGE_BYTES,
    ) -> ResultSlice:
        binding = (
            f"npy-fields:{self.result.tenant_id}:{self.project}:{self.result.result_id}:"
            f"{self.result.fields_artifact.checksum}:{fingerprint(query)}"
        )
        position = 0
        if query.cursor is not None:
            value = decode_cursor(query.cursor, binding)
            if (
                re.fullmatch(r"0|[1-9][0-9]{0,8}", value) is None
                or int(value) > self.index.row_count
            ):
                raise BackendError("CURSOR_INVALID", "Invalid result row position")
            position = int(value)
        rows = []
        scanned, read_bytes, response_bytes = 0, 0, 2048
        started = time.monotonic()
        stop = False
        for block in self.index.blocks:
            if block.row_start + block.row_count <= position:
                continue
            if not may_match(block, query):
                position = block.row_start + block.row_count
                continue
            if read_bytes + block.byte_length > max_scan_bytes:
                break
            _, values = self.block(block)
            read_bytes += block.byte_length
            for row in values[max(0, position - block.row_start) :]:
                if scanned >= max_scan_rows or scanned and time.monotonic() - started >= 2:
                    stop = True
                    break
                if matches(row, query):
                    selected = project(row, query)
                    size = len(selected.model_dump_json().encode()) + 64
                    if response_bytes + size > max_response - 2048:
                        stop = True
                        break
                    rows.append(selected)
                    response_bytes += size
                scanned += 1
                position += 1
                if len(rows) >= query.limit:
                    stop = True
                    break
            if stop:
                break
        return ResultSlice(
            result_id=self.result.result_id,
            quality=self.result.quality,
            provenance=provenance,
            rows=tuple(rows),
            scanned_rows=scanned,
            next_cursor=encode_cursor(binding, str(position))
            if position < self.index.row_count
            else None,
        )
