"""Reviewed spectrum submission and bounded statistical scalar query contracts."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from fea_backend.domain.advanced3d import ResponseChannel, SpectrumSettings
from fea_backend.domain.compilation import Hash
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.models import Contract, Scalar
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery
from fea_backend.domain.spectrum_output import SpectrumTaskOutput
from fea_backend.domain.spectrum_task import FrozenSpectrumTask


class SpectrumSubmission(Contract):
    query: SpectrumDependencyQuery
    expected_review_hash: Hash
    wall_time_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)]
    memory_mib: Annotated[int, Field(strict=True, ge=32, le=2048)]


class SpectrumStatus(Contract):
    job: AnalysisJob
    source: FrozenSpectrumTask
    output: SpectrumTaskOutput | None = None


class SpectrumPeakQuery(Contract):
    offset: Annotated[int, Field(strict=True, ge=0, le=2_000_000)] = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=200)] = 100


class SpectrumPeakRow(Contract):
    index: int
    channel: ResponseChannel
    peak: Annotated[Scalar, Field(ge=0)]
    directional_peaks: Annotated[tuple[Scalar, ...], Field(min_length=1, max_length=3)]


class SpectrumPeakPage(Contract):
    job_id: UUID
    source_result_id: UUID
    settings: SpectrumSettings
    direction_mass_ratios: tuple[Scalar, ...]
    artifact_checksum: Hash
    simultaneous_signed_vector: Literal[False] = False
    warnings: tuple[str, ...]
    rows: Annotated[tuple[SpectrumPeakRow, ...], Field(max_length=200)]
    next_offset: int | None
