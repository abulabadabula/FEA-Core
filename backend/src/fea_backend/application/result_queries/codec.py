"""Incremental NPY packing and bounded decoding; never loads object/pickle arrays."""

import hashlib
import io
import json
import os
import struct
from collections.abc import Callable, Iterable, Iterator, Sequence
from pathlib import Path
from typing import IO, Any

import numpy as np
from pydantic import ValidationError

from fea_backend.domain.contracts import ResultField
from fea_backend.domain.result_layouts import (
    MAX_BLOCK_BYTES,
    MAX_BLOCK_ROWS,
    MAX_BLOCKS,
    MAX_INDEX_BYTES,
    PACK_HEADER_BYTES,
    FieldBlock,
    FieldBlockIndex,
    FieldIndexRef,
)
from fea_backend.errors import BackendError

MAGIC = b"FEANPY\x00\x01"
HEADER = struct.Struct("<8sQQQ32s")
BINARY_MEDIA = "application/vnd.fea.result-slice.v1+binary"
MAX_PAGE_BYTES = 524288
MAX_PAGE_ROWS = 1000
MAX_ROW_BYTES = 65536


def checksum(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def pack_header(reference: FieldIndexRef, rows: int) -> bytes:
    return HEADER.pack(
        MAGIC,
        reference.offset,
        reference.byte_length,
        rows,
        bytes.fromhex(reference.checksum.removeprefix("sha256:")),
    )


def encode_rows(
    rows: Sequence[ResultField],
    *,
    page: dict[str, Any] | None = None,
    maximum: int = MAX_BLOCK_BYTES,
    max_rows: int = MAX_BLOCK_ROWS,
) -> bytes:
    if len(rows) > max_rows:
        raise BackendError("OUTPUT_LIMIT", "Result block row budget exceeded")
    values = np.zeros((len(rows), 6), dtype="<f8")
    metadata = []
    for i, row in enumerate(rows):
        if len(row.components) > 6:
            raise BackendError("OUTPUT_INVALID", "Static NPY fields support at most six components")
        item = row.model_dump(mode="json", exclude={"components"})
        item["_component_count"] = len(row.components)
        if len(json.dumps(item, separators=(",", ":"), allow_nan=False).encode()) > MAX_ROW_BYTES:
            raise BackendError("OUTPUT_LIMIT", "Result metadata row exceeds budget")
        metadata.append(item)
        for j, value in enumerate(row.components):
            values[i, j] = 0.0 if value is None else value
    meta = json.dumps(
        dict(version="fea-result-block/1", rows=metadata, page=page),
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    stream = io.BytesIO()
    stream.write(struct.pack("<I", len(meta)))
    stream.write(meta)
    np.lib.format.write_array(stream, values, version=(2, 0), allow_pickle=False)
    data = stream.getvalue()
    if len(data) > maximum:
        raise BackendError("OUTPUT_LIMIT", "Result block byte budget exceeded")
    return data


def decode_rows(
    data: bytes, *, maximum: int = MAX_BLOCK_BYTES, max_rows: int = MAX_BLOCK_ROWS
) -> tuple[tuple[ResultField, ...], dict[str, Any] | None]:
    try:
        if not 16 <= len(data) <= maximum:
            raise ValueError("Block byte budget")
        meta_length = struct.unpack_from("<I", data)[0]
        if not 1 <= meta_length <= maximum - 16 or 4 + meta_length >= len(data):
            raise ValueError("Metadata length")
        meta = json.loads(data[4 : 4 + meta_length])
        if (
            not isinstance(meta, dict)
            or set(meta) != {"version", "rows", "page"}
            or meta["version"] != "fea-result-block/1"
            or not isinstance(meta["rows"], list)
            or len(meta["rows"]) > max_rows
            or meta["page"] is not None
            and not isinstance(meta["page"], dict)
        ):
            raise ValueError("Block metadata")
        stream = io.BytesIO(data)
        stream.seek(4 + meta_length)
        if np.lib.format.read_magic(stream) != (2, 0):
            raise ValueError("NPY version")
        shape, fortran, dtype = np.lib.format.read_array_header_2_0(stream, max_header_size=512)
        if shape != (len(meta["rows"]), 6) or fortran or dtype.str != "<f8":
            raise ValueError("Numeric NPY layout")
        if len(data) - stream.tell() != len(meta["rows"]) * 48:
            raise ValueError("NPY byte length")
        values = np.frombuffer(
            data, dtype="<f8", count=len(meta["rows"]) * 6, offset=stream.tell()
        ).reshape(shape)
        if not np.isfinite(values).all():
            raise ValueError("Nonfinite numeric values")
        result = []
        for i, item in enumerate(meta["rows"]):
            if not isinstance(item, dict):
                raise ValueError("Row metadata")
            count = item.pop("_component_count")
            if type(count) is not int or not 0 <= count <= 6 or np.any(values[i, count:] != 0):
                raise ValueError("Component count/padding")
            available = item.get("availability", [])
            if available and (
                len(available) != count or any(type(v) is not bool for v in available)
            ):
                raise ValueError("Availability mask")
            components: list[float | None] = []
            for j in range(count):
                if available and not available[j]:
                    if values[i, j] != 0:
                        raise ValueError("Unavailable slot must have neutral payload")
                    components.append(None)
                else:
                    components.append(float(values[i, j]))
            result.append(ResultField.model_validate({**item, "components": components}))
        return tuple(result), meta["page"]
    except (
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        struct.error,
        RecursionError,
        ValidationError,
        UnicodeError,
        EOFError,
    ) as exc:
        raise BackendError("ARTIFACT_CORRUPT", "Invalid bounded NPY result block") from exc


def describe(rows: Sequence[ResultField], offset: int, start: int, data: bytes) -> FieldBlock:
    stations = [r.station for r in rows if r.station is not None]
    points = [r.point_index for r in rows if r.point_index is not None]
    coordinates = [r.coordinates for r in rows if r.coordinates is not None]
    return FieldBlock(
        offset=offset,
        byte_length=len(data),
        checksum=checksum(data),
        row_start=start,
        row_count=len(rows),
        fields=tuple(sorted({r.field for r in rows})),
        case_ids=tuple(sorted({r.case_id for r in rows})),
        entity_ids=tuple(sorted({r.entity_id for r in rows})),
        analysis_entity_ids=tuple(
            sorted({r.analysis_entity_id for r in rows if r.analysis_entity_id})
        ),
        mesh_cell_ids=tuple(sorted({r.mesh_cell_id for r in rows if r.mesh_cell_id})),
        components=tuple(sorted({c for r in rows for c in r.component_names})),
        station_min=min(stations, default=None),
        station_max=max(stations, default=None),
        point_min=min(points, default=None),
        point_max=max(points, default=None),
        coordinate_min=tuple(min(p[i] for p in coordinates) for i in range(3))
        if coordinates
        else None,
        coordinate_max=tuple(max(p[i] for p in coordinates) for i in range(3))
        if coordinates
        else None,
    )


def write_pack(
    path: Path,
    fields: Iterable[ResultField],
    binding: FieldBlockIndex,
    write: Callable[[IO[bytes], bytes], None],
) -> tuple[FieldIndexRef, str, int]:
    blocks: list[FieldBlock] = []
    pending: list[ResultField] = []
    estimated, row_count = 0, 0
    with path.open("x+b") as stream:
        write(stream, b"\x00" * PACK_HEADER_BYTES)

        def flush() -> None:
            nonlocal row_count
            if not pending:
                return
            if len(blocks) >= MAX_BLOCKS:
                raise BackendError("OUTPUT_LIMIT", "Result directory block budget exceeded")
            data = encode_rows(pending)
            blocks.append(describe(pending, stream.tell(), row_count, data))
            write(stream, data)
            row_count += len(pending)
            pending.clear()

        for row in fields:
            if row_count + len(pending) >= 1000000:
                raise BackendError("OUTPUT_LIMIT", "Result row budget exceeded")
            size = len(row.model_dump_json().encode()) + 128
            if pending and (
                len(pending) >= MAX_BLOCK_ROWS or estimated + size > MAX_BLOCK_BYTES - 2048
            ):
                flush()
                estimated = 0
            pending.append(row)
            estimated += size
        flush()
        index = binding.model_copy(update={"row_count": row_count, "blocks": tuple(blocks)})
        data = index.model_dump_json().encode()
        if len(data) > MAX_INDEX_BYTES:
            raise BackendError("OUTPUT_LIMIT", "Result directory byte budget exceeded")
        reference = FieldIndexRef(
            offset=stream.tell(), byte_length=len(data), checksum=checksum(data)
        )
        write(stream, data)
        stream.seek(0)
        stream.write(pack_header(reference, row_count))  # overwrite reserved bytes, not new output
        stream.flush()
        os.fsync(stream.fileno())
        stream.seek(0)
        digest = hashlib.sha256()
        while chunk := stream.read(1048576):
            digest.update(chunk)
    return reference, "sha256:" + digest.hexdigest(), row_count


def read_index(
    read: Callable[[int, int, str], bytes], reference: FieldIndexRef, rows: int, size: int
) -> FieldBlockIndex:
    try:
        expected_header = pack_header(reference, rows)
        if read(0, PACK_HEADER_BYTES, checksum(expected_header)) != expected_header:
            raise ValueError("Pack header")
        if reference.offset + reference.byte_length != size:
            raise ValueError("Pack length")
        data = read(reference.offset, reference.byte_length, reference.checksum)
        index = FieldBlockIndex.model_validate_json(data)
        end = (
            index.blocks[-1].offset + index.blocks[-1].byte_length
            if index.blocks
            else PACK_HEADER_BYTES
        )
        if index.row_count != rows or end != reference.offset:
            raise ValueError("Directory bounds")
        return index
    except (ValueError, ValidationError, struct.error) as exc:
        raise BackendError("ARTIFACT_CORRUPT", "Invalid result pack directory") from exc


def read_file_rows(
    path: Path, reference: FieldIndexRef, rows: int, binding: FieldBlockIndex | None = None
) -> Iterator[ResultField]:
    """Parent-side complete verification with one block in memory, before publication."""
    with path.open("rb") as stream:

        def read(offset: int, length: int, expected: str) -> bytes:
            stream.seek(offset)
            data = stream.read(length)
            if len(data) != length or checksum(data) != expected:
                raise BackendError("ARTIFACT_CORRUPT", "Result window checksum differs")
            return data

        index = read_index(read, reference, rows, path.stat().st_size)
        if binding is not None and index.model_dump(
            exclude={"row_count", "blocks"}
        ) != binding.model_dump(exclude={"row_count", "blocks"}):
            raise BackendError("ARTIFACT_CORRUPT", "Result directory provenance differs")
        for block in index.blocks:
            data = read(block.offset, block.byte_length, block.checksum)
            decoded, page = decode_rows(data)
            if page is not None or describe(decoded, block.offset, block.row_start, data) != block:
                raise BackendError("ARTIFACT_CORRUPT", "Result index differs from actual rows")
            yield from decoded
