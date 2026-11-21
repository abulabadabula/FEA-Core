"""Durable spectrum CSV tasks, separate from static exports and statistical solves."""

from typing import Literal, Self
from uuid import UUID

from pydantic import model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import ArtifactRef
from fea_backend.domain.execution import ProcessMeasurements
from fea_backend.domain.exports import EXPORT_MEMORY_MIB
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.models import Contract
from fea_backend.domain.spectrum_csv import SpectrumCSVReceipt
from fea_backend.domain.spectrum_exchange import SpectrumExportMetadata


class SpectrumCSVRequest(Contract):
    format: Literal["csv"] = "csv"
    expected_receipt_checksum: Hash


class FrozenSpectrumExport(Contract):
    version: Literal["fea-spectrum-export-task/1"] = "fea-spectrum-export-task/1"
    source_job_id: UUID
    source_result_id: UUID
    source_manifest_checksum: Hash
    request: SpectrumCSVRequest
    source: SpectrumExportMetadata

    @model_validator(mode="after")
    def bound_source(self) -> Self:
        source = self.source.source
        if (
            source.output is None
            or self.source_job_id != source.job.job_id
            or self.source_result_id != source.source.source_result_id
            or self.source_manifest_checksum != source.source.source_manifest_checksum
            or self.request.expected_receipt_checksum != source.output.artifact.checksum
        ):
            raise ValueError("SPECTRUM_EXPORT_SOURCE_INVALID")
        return self


class SpectrumExportOutput(Contract):
    version: Literal["fea-spectrum-export-output/1"] = "fea-spectrum-export-output/1"
    artifact: ArtifactRef
    conversion: SpectrumCSVReceipt
    measurements: ProcessMeasurements

    @model_validator(mode="after")
    def completed(self) -> Self:
        if (
            self.artifact.checksum != self.conversion.checksum
            or self.artifact.byte_length != self.conversion.byte_length
            or self.artifact.media_type != "text/csv"
            or self.measurements.exit_code != 0
            or self.measurements.error_code is not None
            or self.measurements.peak_memory_bytes > EXPORT_MEMORY_MIB * 1048576
        ):
            raise ValueError("SPECTRUM_EXPORT_OUTPUT_INVALID")
        return self


class SpectrumExportStatus(Contract):
    job: AnalysisJob
    source: FrozenSpectrumExport
    output: SpectrumExportOutput | None = None
