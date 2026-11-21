"""Bounded static layout; reserved dynamic axes are not execution support."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import ArtifactRef
from fea_backend.domain.models import Contract, Identifier, Scalar, Vector

FieldsEncoding = Literal["jsonl/fea-result-field/1", "fea-indexed-npy/1"]
MAX_BLOCK_ROWS = 128
MAX_BLOCK_BYTES = 262144
MAX_INDEX_BYTES = 2097152
MAX_BLOCKS = 8192
PACK_HEADER_BYTES = 64


class FieldIndexRef(Contract):
    offset: Annotated[int, Field(strict=True, ge=PACK_HEADER_BYTES)]
    byte_length: Annotated[int, Field(strict=True, ge=1, le=MAX_INDEX_BYTES)]
    checksum: Hash


class FieldBlock(Contract):
    offset: Annotated[int, Field(strict=True, ge=PACK_HEADER_BYTES)]
    byte_length: Annotated[int, Field(strict=True, ge=1, le=MAX_BLOCK_BYTES)]
    checksum: Hash
    row_start: Annotated[int, Field(strict=True, ge=0)]
    row_count: Annotated[int, Field(strict=True, ge=1, le=MAX_BLOCK_ROWS)]
    fields: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=MAX_BLOCK_ROWS)]
    case_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=MAX_BLOCK_ROWS)]
    entity_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=MAX_BLOCK_ROWS)]
    analysis_entity_ids: Annotated[tuple[Identifier, ...], Field(max_length=MAX_BLOCK_ROWS)] = ()
    mesh_cell_ids: Annotated[tuple[Identifier, ...], Field(max_length=MAX_BLOCK_ROWS)] = ()
    components: Annotated[tuple[str, ...], Field(max_length=128)] = ()
    station_min: Scalar | None = None
    station_max: Scalar | None = None
    point_min: Annotated[int, Field(ge=0)] | None = None
    point_max: Annotated[int, Field(ge=0)] | None = None
    coordinate_min: Vector | None = None
    coordinate_max: Vector | None = None


class FieldBlockIndex(Contract):
    version: Literal["fea-indexed-npy/1"] = "fea-indexed-npy/1"
    dtype: Literal["<f8"] = "<f8"
    compression: Literal["none"] = "none"
    availability: Literal["explicit-row-metadata"] = "explicit-row-metadata"
    axis: Literal["static_case"] = "static_case"
    result_id: UUID
    revision_id: UUID
    plan_id: UUID
    attempt_id: UUID
    compiled_hash: Hash
    mesh_hash: Hash | None = None
    row_count: Annotated[int, Field(strict=True, ge=0, le=1000000)]
    blocks: Annotated[tuple[FieldBlock, ...], Field(max_length=MAX_BLOCKS)]

    @model_validator(mode="after")
    def contiguous(self) -> Self:
        row, offset = 0, PACK_HEADER_BYTES
        for block in self.blocks:
            if block.row_start != row or block.offset != offset:
                raise ValueError("Result blocks must be contiguous in row and byte order")
            row += block.row_count
            offset += block.byte_length
        if row != self.row_count:
            raise ValueError("Result block row count differs")
        return self


class ResultChunks(Contract):
    artifact: ArtifactRef
    directory: FieldIndexRef
    index: FieldBlockIndex
