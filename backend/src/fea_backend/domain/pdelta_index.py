"""Trusted row ranges into the unchanged, single P-Delta JSON receipt."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.history_index import HistoryRange
from fea_backend.domain.models import Contract, Identifier

RowCount = Annotated[int, Field(strict=True, ge=0, le=2000000)]


class PDeltaCaseIndex(Contract):
    case_id: Identifier
    dofs: Annotated[int, Field(strict=True, ge=1, le=6000)] | None = Field(default=None, exclude_if=lambda v: v is None)
    responses: RowCount
    iterations: Annotated[int, Field(strict=True, ge=1, le=10000)]


class PDeltaBlockRange(HistoryRange):
    case_id: Identifier
    field: Literal['channels', 'values', 'history', 'displacements']
    first_row: RowCount
    row_count: Annotated[int, Field(strict=True, ge=1, le=200)]


class PDeltaArtifactIndex(Contract):
    version: Literal['fea-pdelta-index/1'] = 'fea-pdelta-index/1'
    cases: Annotated[tuple[PDeltaCaseIndex, ...], Field(min_length=1, max_length=32)]
    blocks: Annotated[tuple[PDeltaBlockRange, ...], Field(min_length=1, max_length=4096)]
    artifact_bytes: Annotated[int, Field(strict=True, ge=1, le=67108864)]
    artifact_checksum: Hash

    @model_validator(mode='after')
    def coverage(self) -> Self:
        counts = {c.case_id: c for c in self.cases}
        positions = {(c.case_id, field): 0 for c in self.cases for field in ('channels', 'values', 'history', 'displacements')}
        end = 0
        if len(counts) != len(self.cases):
            raise ValueError('PDELTA_INDEX_CASE_INVALID')
        for block in self.blocks:
            key = (block.case_id, block.field)
            if (key not in positions or block.first_row != positions[key]
                    or block.offset < end or block.offset + block.length > self.artifact_bytes):
                raise ValueError('PDELTA_INDEX_RANGE_INVALID')
            positions[key] += block.row_count
            end = block.offset + block.length
        if any(positions[(c.case_id, field)] != (c.iterations if field == 'history' else (c.dofs or 0) if field == 'displacements' else c.responses)
               for c in self.cases for field in ('channels', 'values', 'history', 'displacements')):
            raise ValueError('PDELTA_INDEX_COVERAGE_INVALID')
        return self
