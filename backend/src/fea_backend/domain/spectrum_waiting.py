"""Frozen request on a modal job; result checksums are bound only after publication."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.advanced3d import SpectrumSettings
from fea_backend.domain.compilation import Hash
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.models import Contract
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery
from fea_backend.domain.spectrum_output import SpectrumTaskOutput
from fea_backend.domain.spectrum_task import FrozenSpectrumTask


class SpectrumWaitingSubmission(Contract):
    expected_plan_hash: Hash
    settings: SpectrumSettings
    wall_time_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)]
    memory_mib: Annotated[int, Field(strict=True, ge=32, le=2048)]


class FrozenSpectrumDependency(Contract):
    version: Literal["fea-spectrum-dependency/1"] = "fea-spectrum-dependency/1"
    source_job_id: UUID
    source_plan_hash: Hash
    query: SpectrumDependencyQuery
    wall_time_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)]
    memory_mib: Annotated[int, Field(strict=True, ge=32, le=2048)]


class SpectrumWaitingStatus(Contract):
    job: AnalysisJob
    dependency: FrozenSpectrumDependency
    resolved: FrozenSpectrumTask | None = None
    output: SpectrumTaskOutput | None = None

    @model_validator(mode="after")
    def binding(self) -> Self:
        if (
            self.job.kind != "response_spectrum"
            or self.job.plan_hash != self.dependency.source_plan_hash
        ):
            raise ValueError("SPECTRUM_DEPENDENCY_BINDING_INVALID")
        if self.resolved is not None and (
            self.resolved.query != self.dependency.query
            or self.resolved.wall_time_seconds != self.dependency.wall_time_seconds
            or self.resolved.memory_mib != self.dependency.memory_mib
        ):
            raise ValueError("SPECTRUM_DEPENDENCY_RESOLUTION_INVALID")
        if self.job.state == "succeeded" and (self.resolved is None or self.output is None):
            raise ValueError("SPECTRUM_DEPENDENCY_OUTPUT_REQUIRED")
        return self
