"""Frozen static exchange tasks on the existing durable job queue."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import ArtifactRef, ResultField, ResultManifest
from fea_backend.domain.execution import ProcessMeasurements
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.mesh_binding import FrozenMeshBinding
from fea_backend.domain.models import Contract
from fea_backend.domain.queries import ExportRequest, ResultOverview, ResultQuery

EXPORT_WALL_MS = 30_000
EXPORT_MEMORY_MIB = 256
EXPORT_MAX_ROWS = 100_000
EXPORT_MAX_BYTES = 16_777_216
EXPORT_MAX_SCANNED_ROWS = 500_000


class FrozenExport(Contract):
    version: Literal["fea-static-export/1"] = "fea-static-export/1"
    source_result_id: UUID
    source_manifest_checksum: Hash
    request: ExportRequest


class ExportOutput(Contract):
    version: Literal["fea-static-export/1"] = "fea-static-export/1"
    artifact: ArtifactRef
    rows: Annotated[int, Field(strict=True, ge=0, le=EXPORT_MAX_ROWS)]
    scanned_rows: Annotated[int, Field(strict=True, ge=0, le=EXPORT_MAX_SCANNED_ROWS)]
    measurements: ProcessMeasurements

    @model_validator(mode="after")
    def verified_completion(self) -> Self:
        if (
            self.artifact.byte_length > EXPORT_MAX_BYTES
            or self.measurements.exit_code != 0
            or self.measurements.error_code is not None
            or self.measurements.peak_memory_bytes > EXPORT_MEMORY_MIB * 1_048_576
        ):
            raise ValueError("Export output exceeds its limits or child did not succeed")
        return self


class ExportStatus(Contract):
    job: AnalysisJob
    source: FrozenExport
    output: ExportOutput | None = None


class StaticExportMetadata(Contract):
    schema_version: Literal["fea-static-export-metadata/1"] = "fea-static-export-metadata/1"
    export_job_id: UUID
    export_attempt_id: UUID
    generated_at: AwareDatetime
    source_manifest_checksum: Hash
    source_manifest: ResultManifest
    source_overview: ResultOverview
    query: ResultQuery
    analysis_kind: Literal["linear_static"]
    dtype: Literal["float64"]
    axes: tuple[str, ...]
    member_signs: str
    mesh: FrozenMeshBinding | None
    summary_scope: Literal["entire frozen source result, not filtered export scope"]
    sampling: str
    time_and_mode: Literal["Not applicable: static cases only"]
    uncovered_checks: tuple[str, ...]
    csv_cell_encoding: str

    @model_validator(mode="after")
    def frozen_source(self) -> Self:
        manifest, overview = self.source_manifest, self.source_overview
        if (manifest.result_id, manifest.revision_id, manifest.plan_id, manifest.attempt_id) != (
            overview.result_id,
            overview.revision_id,
            overview.plan_id,
            overview.attempt_id,
        ):
            raise ValueError("Exchange metadata has inconsistent source lineage")
        return self


class StaticExchange(Contract):
    schema_version: Literal["fea-static-exchange/1"] = "fea-static-exchange/1"
    metadata: StaticExportMetadata
    rows: Annotated[tuple[ResultField, ...], Field(max_length=EXPORT_MAX_ROWS)]
    row_count: Annotated[int, Field(strict=True, ge=0, le=EXPORT_MAX_ROWS)]

    @model_validator(mode="after")
    def complete_rows(self) -> Self:
        if len(self.rows) != self.row_count:
            raise ValueError("Exchange row count differs")
        return self
