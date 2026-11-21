"""Leased CSV task -> authorized private spool -> isolated writer -> fenced artifact."""

import tempfile
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from typing import Protocol

from pydantic import ValidationError

from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.ports import ExecutionCheck, WorkerQueue
from fea_backend.application.jobs.service import JobService
from fea_backend.application.result_queries.spectra import SpectrumService
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.jobs import AnalysisJob, JobLease, LeaseToken
from fea_backend.domain.spectrum_exchange import EXCHANGE_SUFFIX, exchange_prefix
from fea_backend.domain.spectrum_exports import FrozenSpectrumExport, SpectrumExportOutput
from fea_backend.errors import BackendError
from fea_backend.workers.monitor.lease import LeaseMonitor
from fea_backend.workers.runner.spectrum_export import convert_spectrum_csv


class SpectrumCSVPublisher(Protocol):
    def publish(
        self,
        token: LeaseToken,
        check: ExecutionCheck,
        artifact: ArtifactDescriptor,
        output: SpectrumExportOutput,
    ) -> AnalysisJob: ...


class SpectrumCSVRunner:
    def __init__(
        self,
        queue: WorkerQueue,
        jobs: JobService,
        artifacts: ArtifactService,
        spectra: SpectrumService,
        publisher: SpectrumCSVPublisher,
        directory: Path,
        shutdown: Event,
    ):
        self.queue, self.jobs, self.artifacts = queue, jobs, artifacts
        self.spectra, self.publisher = spectra, publisher
        self.directory, self.shutdown = directory.resolve(), shutdown

    def run(self, lease: JobLease) -> AnalysisJob:
        try:
            return self._run(lease)
        except (OSError, ValueError, ValidationError):
            raise BackendError("EXPORT_OUTPUT_INVALID", "Invalid or incomplete CSV files") from None

    def _run(self, lease: JobLease) -> AnalysisJob:
        task = FrozenSpectrumExport.model_validate(lease.task_payload)
        authorization = self.queue.execution_authorization(lease.token)
        identity, project = authorization.identity, authorization.project_id
        self.jobs.check_execution(authorization)
        with LeaseMonitor(
            self.queue, lease, self.jobs.check_execution, min(5, self.jobs.policy.lease_seconds / 3)
        ) as monitor:

            def check() -> None:
                monitor.require_live()
                if self.shutdown.is_set() or monitor.cancel.is_set():
                    raise BackendError("CANCELLED", "Spectrum CSV task cancelled")

            metadata = self.spectra.export_metadata(identity, project, task.source_job_id)
            if metadata != task.source:
                raise BackendError("SPECTRUM_EXPORT_CONFLICT", "Frozen source differs")
            published = metadata.source.output
            assert published is not None
            self.directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="spectrum-csv-", dir=self.directory) as temp:
                private = Path(temp)
                source = private / "exchange.json"
                with source.open("xb") as spool:
                    spool.write(exchange_prefix(metadata))
                    with self.artifacts.open_range(
                        identity, project, published.artifact.artifact_id
                    ) as (descriptor, chunks):
                        if descriptor.reference() != published.artifact:
                            raise BackendError(
                                "EXPORT_INTEGRITY_INVALID", "Spectrum source differs"
                            )
                        count = 0
                        for chunk in chunks:
                            check()
                            count += len(chunk)
                            if count > published.artifact.byte_length:
                                raise BackendError(
                                    "EXPORT_INTEGRITY_INVALID", "Source exceeds length"
                                )
                            spool.write(chunk)
                        if count != published.artifact.byte_length:
                            raise BackendError("EXPORT_INTEGRITY_INVALID", "Source is incomplete")
                    spool.write(EXCHANGE_SUFFIX)
                check()
                if self.spectra.export_metadata(identity, project, task.source_job_id) != metadata:
                    raise BackendError("SPECTRUM_EXPORT_CONFLICT", "Source changed during read")
                remaining = (lease.deadline_at - datetime.now(UTC)).total_seconds()
                if remaining <= 0:
                    raise BackendError("WALL_TIME_LIMIT", "CSV task deadline elapsed")
                output_path = private / "spectrum.csv"
                conversion, measurements = convert_spectrum_csv(
                    source,
                    output_path,
                    wall_seconds=min(30, remaining),
                    export_job_id=lease.job.job_id,
                    export_attempt_id=lease.token.attempt_id,
                    cancel=lambda: monitor.cancel.is_set() or self.shutdown.is_set(),
                )
                check()
                if conversion.source_receipt_checksum != published.artifact.checksum:
                    raise BackendError("EXPORT_INTEGRITY_INVALID", "Converted source differs")
                with output_path.open("rb") as data:
                    artifact = self.artifacts.stage(
                        identity,
                        project,
                        data,
                        format="csv",
                        media_type="text/csv",
                        kind="result_export",
                        revision_id=lease.job.revision_id,
                        attempt_id=lease.token.attempt_id,
                        job_id=lease.job.job_id,
                    )
                artifact = self.artifacts.verify_staged(identity, project, artifact.artifact_id)
                check()
                self.spectra.export_metadata(identity, project, task.source_job_id)
                return self.publisher.publish(
                    lease.token,
                    self.jobs.check_execution,
                    artifact,
                    SpectrumExportOutput(
                        artifact=artifact.reference(),
                        conversion=conversion,
                        measurements=measurements,
                    ),
                )
