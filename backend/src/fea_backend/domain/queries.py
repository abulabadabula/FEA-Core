"""Bounded public planning, queue and result-read contracts (no transport dependencies)."""

from typing import Annotated, Literal, Self, get_args
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import AnalysisPlan, PlanInput, ResultField, ResultManifest
from fea_backend.domain.jobs import AnalysisJob, JobOptions
from fea_backend.domain.modal import ModalOverview
from fea_backend.domain.models import Contract, Identifier, Vector
from fea_backend.domain.results import EnvelopeComponent, QualityReport, ResultSummary
from fea_backend.domain.timing import OutputTransfers, QueueTiming, StageTimings

PLAN_VALIDITY_SECONDS = 900


class FrozenPlan(Contract):
    plan: AnalysisPlan
    created_at: AwareDatetime
    expires_at: AwareDatetime


class CreatePlanRequest(Contract):
    revision_id: UUID
    request: PlanInput


class SubmitJobRequest(Contract):
    plan_id: UUID
    expected_plan_hash: Hash
    options: JobOptions = JobOptions()


class JobPage(Contract):
    items: tuple[AnalysisJob, ...]
    next_cursor: str | None


class ResultProvenance(Contract):
    revision_hash: Hash
    plan_hash: Hash
    compiled_hash: Hash
    implementation_hash: Hash
    policy_hash: Hash
    raw_checksum: Hash
    version: str


class ResultOverview(Contract):
    timings_ms: StageTimings = Field(default_factory=dict, exclude_if=lambda value: not value)
    queue_timing: QueueTiming | None = Field(default=None, exclude_if=lambda value: value is None)
    output_transfers: OutputTransfers = Field(default=(), exclude_if=lambda value: not value)
    result_id: UUID
    job_id: UUID
    revision_id: UUID
    plan_id: UUID
    attempt_id: UUID
    quality: Literal["passed", "warning"]
    created_at: AwareDatetime
    summary: ResultSummary
    quality_report: QualityReport
    provenance: ResultProvenance


class ResultQuery(Contract):
    field: Annotated[
        str,
        Field(
            min_length=1,
            max_length=64,
            json_schema_extra={
                "enum": list(get_args(ResultField.model_fields["field"].annotation))
            },
        ),
    ]
    case_ids: Annotated[tuple[Identifier, ...], Field(max_length=128)] = ()
    entity_ids: Annotated[tuple[Identifier, ...], Field(max_length=256)] = ()
    components: Annotated[tuple[Identifier, ...], Field(max_length=6)] = ()
    analysis_entity_ids: Annotated[tuple[Identifier, ...], Field(max_length=256)] = ()
    mesh_cell_ids: Annotated[tuple[Identifier, ...], Field(max_length=256)] = ()
    mesh_hash: Hash | None = None
    point_indices: Annotated[
        tuple[Annotated[int, Field(strict=True, ge=0)], ...], Field(max_length=256)
    ] = ()
    coordinate_min: Vector | None = None
    coordinate_max: Vector | None = None
    station_min: Annotated[float | None, Field(ge=0, allow_inf_nan=False)] = None
    station_max: Annotated[float | None, Field(ge=0, allow_inf_nan=False)] = None
    limit: Annotated[int, Field(strict=True, ge=1, le=1000)] = 200
    cursor: Annotated[str | None, Field(max_length=2048)] = None

    @model_validator(mode="after")
    def valid_filter(self) -> Self:
        if self.field not in get_args(ResultField.model_fields["field"].annotation):
            raise ValueError("Unsupported result field")
        if self.station_min is not None and self.station_max is not None:
            if self.station_min > self.station_max:
                raise ValueError("Station bounds are reversed")
        if not self.field.startswith("member_") and (
            self.station_min is not None or self.station_max is not None
        ):
            raise ValueError("Stations apply only to member fields")
        if (
            self.coordinate_min is not None
            and self.coordinate_max is not None
            and any(a > b for a, b in zip(self.coordinate_min, self.coordinate_max, strict=True))
        ):
            raise ValueError("Coordinate bounds are reversed")
        for values in (
            self.case_ids,
            self.entity_ids,
            self.components,
            self.analysis_entity_ids,
            self.mesh_cell_ids,
            self.point_indices,
        ):
            if len(set(values)) != len(values):
                raise ValueError("Duplicate query filters")
        return self


class ResultSlice(Contract):
    result_id: UUID
    quality: Literal["passed", "warning"]
    provenance: ResultProvenance
    rows: tuple[ResultField, ...]
    scanned_rows: Annotated[int, Field(ge=0)]
    next_cursor: str | None


class ResultPresentation(Contract):
    overview: ResultOverview | ModalOverview
    manifest: ResultManifest


class ResultDescriptor(Contract):
    """Authorized type discovery without requiring submission permission."""

    result_id: UUID
    job_id: UUID
    revision_id: UUID
    plan_id: UUID
    attempt_id: UUID
    analysis: Literal["linear_static", "modal"]


class EnvelopeQuery(Contract):
    envelope_id: Identifier
    field: Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z_]*$")] | None = (
        None
    )
    entity_ids: Annotated[tuple[Identifier, ...], Field(max_length=100)] = ()
    components: Annotated[tuple[Identifier, ...], Field(max_length=12)] = ()
    limit: Annotated[int, Field(strict=True, ge=1, le=500)] = 100
    cursor: Annotated[str, Field(max_length=2048)] | None = None

    @model_validator(mode="after")
    def unique_filters(self) -> Self:
        if len(set(self.entity_ids)) != len(self.entity_ids) or len(set(self.components)) != len(
            self.components
        ):
            raise ValueError("Duplicate envelope filters")
        return self


class EnvelopeSlice(Contract):
    result_id: UUID
    quality: Literal["passed", "warning"]
    provenance: ResultProvenance
    rows: tuple[EnvelopeComponent, ...]
    scanned_rows: Annotated[int, Field(ge=0)]
    next_cursor: str | None


class ExportRequest(Contract):
    format: Literal["csv", "json"]
    query: ResultQuery

    @model_validator(mode="after")
    def complete_scope(self) -> Self:
        if self.query.cursor is not None:
            raise ValueError("Exports start at the beginning of the selected scope")
        return self
