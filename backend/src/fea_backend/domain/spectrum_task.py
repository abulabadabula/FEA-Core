"""Immutable spectrum task on the shared durable queue; explicit resource limits."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from fea_backend.domain.compilation import Hash
from fea_backend.domain.models import Contract
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery


class FrozenSpectrumTask(Contract):
    version: Literal["fea-spectrum-task/1"] = "fea-spectrum-task/1"
    source_result_id: UUID
    source_manifest_checksum: Hash
    source_raw_checksum: Hash
    query: SpectrumDependencyQuery
    wall_time_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)]
    memory_mib: Annotated[int, Field(strict=True, ge=32, le=2048)]
