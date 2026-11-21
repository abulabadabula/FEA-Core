"""Trusted byte ranges inside one atomically published JSON history artifact."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.models import Contract, Scalar

HistoryStorageField = Literal[
    "signed_responses", "relative_accelerations", "absolute_accelerations", "modal_coordinates",
]
Index = Annotated[int, Field(strict=True, ge=0, le=2000000)]


class HistoryRange(Contract):
    offset: Annotated[int, Field(strict=True, ge=0, le=67108864)]
    length: Annotated[int, Field(strict=True, ge=1, le=2097152)]
    checksum: Hash


class HistoryBlockRange(HistoryRange):
    field: HistoryStorageField
    entity_start: Index
    entity_count: Annotated[int, Field(strict=True, ge=1, le=512)]
    first_time_index: Annotated[int, Field(strict=True, ge=0, le=50000)]
    last_time_index: Annotated[int, Field(strict=True, ge=0, le=50000)]
    sample_count: Annotated[int, Field(strict=True, ge=1, le=128)]


class HistoryStoredBlock(Contract):
    field: HistoryStorageField
    entity_start: Index
    time_indices: Annotated[tuple[Index, ...], Field(min_length=1, max_length=128)]
    times_s: Annotated[tuple[Scalar, ...], Field(min_length=1, max_length=128)]
    values: Annotated[tuple[tuple[Scalar, ...], ...], Field(min_length=1, max_length=128)]

    @model_validator(mode="after")
    def shape(self) -> Self:
        if (len(self.times_s) != len(self.time_indices) or len(self.values) != len(self.time_indices)
                or not 1 <= len(self.values[0]) <= 512
                or any(len(row) != len(self.values[0]) for row in self.values)
                or any(b <= a for a, b in zip(self.time_indices, self.time_indices[1:]))
                or any(b <= a for a, b in zip(self.times_s, self.times_s[1:]))):
            raise ValueError("HISTORY_BLOCK_SHAPE_INVALID")
        return self


class HistoryArtifactIndex(Contract):
    version: Literal["fea-history-index/1"] = "fea-history-index/1"
    receipt: HistoryRange
    blocks: Annotated[tuple[HistoryBlockRange, ...], Field(min_length=1, max_length=4096)]
    artifact_bytes: Annotated[int, Field(strict=True, ge=1, le=67108864)]
    artifact_checksum: Hash

    @model_validator(mode="after")
    def bounded_ranges(self) -> Self:
        end = self.receipt.offset + self.receipt.length
        for block in self.blocks:
            if (block.offset < end or block.first_time_index > block.last_time_index
                    or block.offset + block.length > self.artifact_bytes):
                raise ValueError("HISTORY_INDEX_RANGE_INVALID")
            end = block.offset + block.length
        if self.receipt.offset + self.receipt.length > self.artifact_bytes:
            raise ValueError("HISTORY_INDEX_RANGE_INVALID")
        return self
