"""Reviewed modal-history tasks on the existing durable queue."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import ArtifactRef
from fea_backend.domain.execution import ProcessMeasurements
from fea_backend.domain.inelastic3d import ModalHistorySettings
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.history_chunks import HistoryChunk
from fea_backend.domain.history_index import HistoryArtifactIndex
from fea_backend.domain.advanced3d import ResponseChannel
from fea_backend.domain.models import Dof, Identifier
from fea_backend.domain.modal import ModalContext, ModalReferenceQuery
from fea_backend.domain.models import Contract


class HistoryDependencyQuery(Contract):
    modal: ModalReferenceQuery
    settings: ModalHistorySettings

    @model_validator(mode="after")
    def matching_modal(self) -> Self:
        if self.settings.mass != self.modal.input.mass or self.settings.modal != self.modal.input.settings:
            raise ValueError("HISTORY_MODAL_SETTINGS_MISMATCH")
        modes = self.settings.modal.modes
        if any(len(v) not in (0, modes) for v in (
            self.settings.initial_coordinates, self.settings.initial_velocities,
        )):
            raise ValueError("HISTORY_INITIAL_DIMENSION")
        return self


class HistoryReview(Contract):
    context: ModalContext
    query: HistoryDependencyQuery
    source_manifest_checksum: Hash
    source_raw_checksum: Hash
    review_hash: Hash
    warnings: tuple[str, ...]


class HistorySubmission(Contract):
    query: HistoryDependencyQuery
    expected_review_hash: Hash
    wall_time_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)]
    memory_mib: Annotated[int, Field(strict=True, ge=32, le=2048)]


class FrozenHistoryTask(Contract):
    version: Literal["fea-history-task/1"] = "fea-history-task/1"
    source_result_id: UUID
    source_manifest_checksum: Hash
    source_raw_checksum: Hash
    query: HistoryDependencyQuery
    wall_time_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)]
    memory_mib: Annotated[int, Field(strict=True, ge=32, le=2048)]


class HistoryTaskOutput(Contract):
    version: Literal["fea-history-output/1"] = "fea-history-output/1"
    artifact: ArtifactRef
    task_hash: Hash
    modal_raw_hash: Hash
    measurements: ProcessMeasurements
    index: HistoryArtifactIndex | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def completed(self) -> Self:
        if (self.measurements.error_code is not None or self.measurements.exit_code != 0
                or not 0 < self.artifact.byte_length <= 67108864
                or (self.index is not None and (self.index.artifact_bytes != self.artifact.byte_length
                    or self.index.artifact_checksum != self.artifact.checksum))):
            raise ValueError("HISTORY_OUTPUT_INVALID")
        return self


class HistoryStatus(Contract):
    job: AnalysisJob
    source: FrozenHistoryTask
    output: HistoryTaskOutput | None = None


class HistorySliceQuery(Contract):
    field: Literal["signed_responses", "relative_accelerations", "absolute_accelerations"]
    entity_indices: Annotated[tuple[int, ...], Field(min_length=1, max_length=512)]
    first_time_index: Annotated[int, Field(strict=True, ge=0, le=50000)] = 0
    last_time_index: Annotated[int, Field(strict=True, ge=0, le=50000)] = 50000
    limit: Annotated[int, Field(strict=True, ge=1, le=256)] = 128

    @model_validator(mode="after")
    def bounded_query(self) -> Self:
        if (min(self.entity_indices) < 0 or len(set(self.entity_indices)) != len(self.entity_indices)
                or self.first_time_index > self.last_time_index
                or self.limit * len(self.entity_indices) > 65536):
            raise ValueError("HISTORY_QUERY_INVALID")
        return self


class HistorySlicePage(Contract):
    job_id: UUID
    artifact_checksum: Hash
    chunk: HistoryChunk | None
    next_time_index: int | None


class HistoryMetadata(Contract):
    job_id: UUID
    artifact_checksum: Hash
    settings: ModalHistorySettings
    channels: Annotated[tuple[ResponseChannel, ...], Field(max_length=2000000)]
    dof_keys: Annotated[tuple[tuple[Identifier, Dof], ...], Field(max_length=6000)]
    sample_count: Annotated[int, Field(ge=1, le=50001)]
    support_basis: Literal["retained_modal_restoring_force"] = "retained_modal_restoring_force"
    # Exact peaks are channel quantities, not a simultaneous deformed shape.
    minima: tuple[float, ...]
    maxima: tuple[float, ...]
    minimum_internal_steps: tuple[int, ...]
    maximum_internal_steps: tuple[int, ...]
