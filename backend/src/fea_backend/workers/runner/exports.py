"""Bounded query pages -> private spool -> isolated writer -> atomic publication."""

import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from typing import Protocol

from pydantic import ValidationError

from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.ports import ExecutionCheck, WorkerQueue
from fea_backend.application.jobs.service import JobService
from fea_backend.application.result_queries.export_writer import BoundedSink
from fea_backend.application.result_queries.service import ResultQueries
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.execution import ProcessLimits, ProgressEvent
from fea_backend.domain.exports import (
    EXPORT_MAX_BYTES,
    EXPORT_MAX_ROWS,
    EXPORT_MAX_SCANNED_ROWS,
    EXPORT_MEMORY_MIB,
    ExportOutput,
    FrozenExport,
    StaticExportMetadata,
)
from fea_backend.domain.jobs import AnalysisJob, JobLease, LeaseToken
from fea_backend.errors import BackendError
from fea_backend.workers.monitor.lease import LeaseMonitor
from fea_backend.workers.monitor.process import run_process
from fea_backend.workers.runner.numerical import read_small


class ExportPublisher(Protocol):
    def publish(
        self,
        token: LeaseToken,
        check: ExecutionCheck,
        artifact: ArtifactDescriptor,
        output: ExportOutput,
    ) -> AnalysisJob: ...


class ExportRunner:
    def __init__(
        self,
        queue: WorkerQueue,
        jobs: JobService,
        artifacts: ArtifactService,
        queries: ResultQueries,
        publisher: ExportPublisher,
        directory: Path,
        shutdown: Event,
    ) -> None:
        self.queue, self.jobs, self.artifacts = queue, jobs, artifacts
        self.queries, self.publisher = queries, publisher
        self.directory, self.shutdown = directory.resolve(), shutdown

    def run(self, lease: JobLease) -> AnalysisJob:
        try:
            return self._run(lease)
        except (OSError, ValueError, ValidationError):
            raise BackendError(
                "EXPORT_OUTPUT_INVALID", "Invalid or incomplete export files"
            ) from None

    def _run(self, lease: JobLease) -> AnalysisJob:
        if lease.plan.request.kind != "linear_static":
            raise BackendError("EXPORT_ANALYSIS_UNSUPPORTED", "Only static exchange is supported")
        frozen = FrozenExport.model_validate(lease.task_payload)
        authorization = self.queue.execution_authorization(lease.token)
        identity, project = authorization.identity, authorization.project_id
        self.jobs.check_execution(authorization)
        result = self.queries.results.get(identity, project, frozen.source_result_id)
        if result.manifest_artifact.checksum != frozen.source_manifest_checksum:
            raise BackendError("EXPORT_INTEGRITY_INVALID", "Frozen export source differs")
        overview = self.queries.summary(identity, project, result.result_id)
        normalization = result.header.normalization
        metadata = {
            "schema_version": "fea-static-export-metadata/1",
            "export_job_id": str(lease.job.job_id),
            "export_attempt_id": str(lease.token.attempt_id),
            "generated_at": datetime.now(UTC).isoformat(),
            "source_manifest_checksum": frozen.source_manifest_checksum,
            "source_manifest": result.manifest.model_dump(mode="json"),
            "source_overview": overview.model_dump(mode="json"),
            "query": frozen.request.query.model_dump(mode="json"),
            "analysis_kind": "linear_static",
            "dtype": normalization.dtype,
            "axes": list(normalization.axes),
            "member_signs": normalization.member_signs,
            "mesh": normalization.mesh.model_dump(mode="json") if normalization.mesh else None,
            "summary_scope": "entire frozen source result, not filtered export scope",
            "sampling": (
                "All matching normalized rows; member candidate stations and surface "
                "integration points; no resampling. Extrema basis is the source summary "
                "basis, not a continuous-field maximum guarantee."
            ),
            "time_and_mode": "Not applicable: static cases only",
            "uncovered_checks": [
                "Design-code compliance is not checked",
                "Dynamics, nonlinear response, fatigue and buckling are not checked",
                "Stress scope: " + overview.summary.stress_scope,
            ],
            "csv_cell_encoding": (
                "fea-static-csv/1: JSON field cells; ordered metadata records contain "
                "part, parts and text (4096-character JSON chunks); join text then parse JSON"
            ),
        }
        self.directory.mkdir(parents=True, exist_ok=True)
        with LeaseMonitor(
            self.queue, lease, self.jobs.check_execution, min(5, self.jobs.policy.lease_seconds / 3)
        ) as monitor:

            def check() -> None:
                monitor.require_live()
                if self.shutdown.is_set():
                    raise BackendError("CANCELLED", "Worker is stopping")
                if datetime.now(UTC) >= lease.deadline_at:
                    raise BackendError("WALL_TIME_LIMIT", "Export deadline elapsed")

            with tempfile.TemporaryDirectory(prefix="export-", dir=self.directory) as temporary:
                private = Path(temporary).resolve()
                if not private.is_relative_to(self.directory):
                    raise BackendError("WORK_DIRECTORY_INVALID", "Export directory escapes root")
                check()
                monitor.progress(ProgressEvent(phase="postprocessing"))
                data = StaticExportMetadata.model_validate(metadata).model_dump_json().encode()
                if len(data) > 1_048_576:
                    raise BackendError("EXPORT_BYTE_LIMIT", "Export metadata exceeds budget")
                (private / "metadata.json").write_bytes(data)
                count, scanned, pages = 0, 0, 0
                query = frozen.request.query
                with (private / "rows.jsonl").open("xb") as stream:
                    sink = BoundedSink(stream)
                    while True:
                        check()
                        page = self.queries.query(identity, project, result.result_id, query)
                        scanned += page.scanned_rows
                        pages += 1
                        if scanned > EXPORT_MAX_SCANNED_ROWS or pages > 5001:
                            raise BackendError("EXPORT_SCAN_LIMIT", "Narrow export scope")
                        for row in page.rows:
                            check()
                            count += 1
                            if count > EXPORT_MAX_ROWS:
                                raise BackendError("EXPORT_ROW_LIMIT", "Narrow export scope")
                            sink.write(row.model_dump_json() + "\n")
                        if page.next_cursor is None:
                            break
                        if page.next_cursor == query.cursor:
                            raise BackendError(
                                "EXPORT_CURSOR_INVALID", "Export query made no progress"
                            )
                        query = query.model_copy(update={"cursor": page.next_cursor})
                check()
                output_dir = private / "output"
                output_dir.mkdir()
                remaining = (lease.deadline_at - datetime.now(UTC)).total_seconds()
                measurements = run_process(
                    (
                        sys.executable,
                        "-I",
                        "-m",
                        "fea_backend.workers.export_child",
                        frozen.request.format,
                    ),
                    output_dir,
                    ProcessLimits(
                        wall_seconds=remaining,
                        cpu_seconds=remaining,
                        memory_mib=EXPORT_MEMORY_MIB,
                        output_bytes=EXPORT_MAX_BYTES + 4096,
                    ),
                    cancel=lambda: monitor.cancel.is_set() or self.shutdown.is_set(),
                )
                check()
                if measurements.error_code is not None:
                    raise BackendError(measurements.error_code, "Isolated export writer failed")
                outcome = json.loads(read_small(output_dir / "outcome.json", 1024))
                if outcome.get("error_code"):
                    raise BackendError(outcome["error_code"], "Export writer rejected scope")
                if outcome.get("rows") != count:
                    raise BackendError("EXPORT_INTEGRITY_INVALID", "Writer row count differs")
                monitor.progress(ProgressEvent(phase="publishing"))
                with (output_dir / ("export." + frozen.request.format)).open("rb") as source:
                    artifact = self.artifacts.stage(
                        identity,
                        project,
                        source,
                        revision_id=lease.job.revision_id,
                        job_id=lease.job.job_id,
                        attempt_id=lease.token.attempt_id,
                        kind="result_export",
                        format=frozen.request.format,
                        media_type="text/csv"
                        if frozen.request.format == "csv"
                        else "application/json",
                    )
                artifact = self.artifacts.verify_staged(identity, project, artifact.artifact_id)
                check()
                return self.publisher.publish(
                    lease.token,
                    self.jobs.check_execution,
                    artifact,
                    ExportOutput(
                        artifact=artifact.reference(),
                        rows=count,
                        scanned_rows=scanned,
                        measurements=measurements,
                    ),
                )
