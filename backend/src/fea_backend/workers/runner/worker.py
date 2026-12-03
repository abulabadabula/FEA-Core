"""Claim -> frozen revision -> isolated child -> verified storage -> atomic publication."""

from fea_backend.workers.runner.direct_history_task import DirectRunner

import io
import json
import math
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from time import perf_counter
from typing import Literal
from uuid import UUID, uuid4

from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.ports import WorkerQueue
from fea_backend.application.jobs.service import JobService
from fea_backend.domain.artifacts import ArtifactDescriptor, ArtifactFormat
from fea_backend.domain.execution import (
    AnyPublishedResult,
    ProcessLimits,
    ProgressEvent,
    SolveContext,
)
from fea_backend.domain.jobs import AnalysisJob, ExecutionAuthorization, JobLease
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.timing import QueueTiming
from fea_backend.errors import BackendError, DirectAttemptError, PDeltaAttemptError, AxialAttemptError, MaterialStaticAttemptError
from fea_backend.telemetry import LOGGER, Metrics, log_context, log_event, set_phase, worker_stage
from fea_backend.workers.monitor.lease import LeaseMonitor
from fea_backend.workers.publication.ports import ResultPublisher
from fea_backend.workers.runner.exports import ExportRunner
from fea_backend.workers.runner.numerical import execute
from fea_backend.workers.runner.executor import NumericalExecutor
from fea_backend.workers.runner.spectrum_csv_task import SpectrumCSVRunner
from fea_backend.workers.runner.spectrum_task import SpectrumRunner
from fea_backend.workers.runner.history_task import HistoryRunner
from fea_backend.workers.runner.pdelta_task import PDeltaRunner
from fea_backend.workers.runner.unilateral_task import AxialRunner

ArtifactOutput = tuple[str, Literal['result_field', 'diagnostic'], ArtifactFormat, str]
from fea_backend.workers.runner.material_static_task import MaterialStaticRunner


class Worker:
    def __init__(
        self,
        queue: WorkerQueue,
        jobs: JobService,
        artifacts: ArtifactService,
        publisher: ResultPublisher,
        directory: Path,
        *,
        worker_id: UUID | None = None,
        heartbeat_seconds: float = 5,
        blas_threads: int = 1,
        output_bytes: int = 67108864,
        shutdown: Event | None = None,
        export_runner: ExportRunner | None = None,
        spectrum_runner: SpectrumRunner | None = None,
        spectrum_export_runner: SpectrumCSVRunner | None = None,
        history_runner: HistoryRunner | None = None,
        pdelta_runner: PDeltaRunner | None = None,
        axial_runner: AxialRunner | None = None,
        material_static_runner: MaterialStaticRunner | None = None,
        direct_runner: DirectRunner | None = None,
        numerical_executor: NumericalExecutor | None = None,
        parallel_artifacts: bool = False,
    ) -> None:
        if (
            heartbeat_seconds <= 0
            or not 1 <= blas_threads <= 32
            or not 1024 <= output_bytes <= 1073741824
        ):
            raise ValueError("Bounded heartbeat and BLAS settings required")
        self.queue, self.jobs, self.artifacts, self.publisher = queue, jobs, artifacts, publisher
        self.directory = directory.resolve()
        self.worker_id = worker_id or uuid4()
        self.heartbeat_seconds, self.blas_threads = heartbeat_seconds, blas_threads
        self.output_bytes = min(output_bytes, artifacts.max_bytes)
        self.shutdown = shutdown or Event()
        self.export_runner = export_runner
        self.spectrum_runner = spectrum_runner
        self.spectrum_export_runner = spectrum_export_runner
        self.history_runner = history_runner
        self.pdelta_runner = pdelta_runner
        self.axial_runner = axial_runner
        self.material_static_runner = material_static_runner
        self.direct_runner = direct_runner
        self.numerical_executor = numerical_executor
        self.parallel_artifacts = parallel_artifacts
        self.metrics = Metrics(("attempt",))

    def tick(self) -> AnalysisJob | AnyPublishedResult | None:
        if self.shutdown.is_set():
            return None
        self.queue.reap(limit=100)
        lease = self.queue.claim(self.worker_id, self.jobs.check_execution)
        if lease is None:
            return None
        authorization = self.queue.execution_authorization(lease.token)
        result = self.run_claimed(lease)
        if result is not None and not isinstance(result, AnalysisJob):
            from fea_backend.application.jobs.runs import RunService

            try:
                scope = self.jobs.authorization.revalidate(
                    authorization.identity, lease.job.project_id, "analysis:submit"
                )[1]
                with self.jobs.work(scope) as work:
                    run = work.runs.for_job(lease.job.job_id)
                if run is not None:
                    RunService(self.jobs).advance(authorization.identity, lease.job.project_id, run)
            except BackendError:
                # The completed result remains available; explicit run resume retries admission.
                pass
        return result

    def run_claimed(
        self, lease: JobLease, *, queue_timing: QueueTiming | None = None,
        handoff_ms: float | None = None,
    ) -> AnalysisJob | AnyPublishedResult | None:
        """Execute an already fenced lease; cloud consumers never call the polling tick."""
        with log_context(
            trace_id=uuid4().hex,
            job_id=str(lease.job.job_id),
            attempt_id=str(lease.token.attempt_id),
            engine=lease.plan.solver.engine,
            phase="loading",
        ):
            return self._attempt(lease, queue_timing, handoff_ms)

    def _attempt(
        self, lease: JobLease, queue_timing: QueueTiming | None = None,
        handoff_ms: float | None = None,
    ) -> AnalysisJob | AnyPublishedResult | None:
        started, outcome = perf_counter(), "failed"
        log_event(
            LOGGER,
            "worker_started",
            phase="loading",
            queue_wait_ms=max(
                0, (datetime.now(UTC) - lease.job.available_at).total_seconds() * 1000
            ),
        )
        try:
            if handoff_ms is not None:
                result = self.run(lease, queue_timing=queue_timing, handoff_ms=handoff_ms)
            else:
                result = self.run(lease, queue_timing=queue_timing) if queue_timing else self.run(lease)
            outcome = "success"
            if isinstance(result, AnalysisJob):
                log_event(
                    LOGGER,
                    "export_completed",
                    phase="publishing",
                    elapsed_ms=(perf_counter() - started) * 1000,
                )
                return result
            log_event(
                LOGGER,
                "worker_completed",
                phase="publishing",
                result_id=str(result.result_id),
                cpu_ms=result.measurements.cpu_ms,
                peak_memory_bytes=result.measurements.peak_memory_bytes,
                output_bytes=result.measurements.output_bytes,
                elapsed_ms=(perf_counter() - started) * 1000,
            )
            return result
        except BackendError as exc:
            if self.shutdown.is_set() and exc.code == "CANCELLED":
                exc = BackendError("WORKER_LOST", "Operator stopped this worker attempt")
            log_event(LOGGER, "worker_failed", error_code=exc.code)
            # No blind retry on a stale fence. Reaper owns recovery after lease loss.
            if exc.code == "JOB_OWNERSHIP_LOST":
                try:
                    return self.queue.acknowledge_cancel(lease.token)
                except BackendError as cancelled:
                    if cancelled.code in {
                        "JOB_OWNERSHIP_LOST",
                        "CANCEL_NOT_REQUESTED",
                        "DB_UNAVAILABLE",
                    }:
                        return None
                    raise
            try:
                if exc.code == "CANCELLED":
                    return self.queue.acknowledge_cancel(lease.token)
                code = "NETWORK_FAILURE" if exc.code == "DB_UNAVAILABLE" else exc.code
                if isinstance(exc, (DirectAttemptError, PDeltaAttemptError, AxialAttemptError, MaterialStaticAttemptError)):
                    return self.queue.fail(lease.token, code, diagnostic=exc.report)
                return self.queue.fail(lease.token, code)
            except BackendError as settling:
                if settling.code in {"JOB_OWNERSHIP_LOST", "DB_UNAVAILABLE"}:
                    return None
                raise
        except Exception:
            log_event(LOGGER, "worker_interrupted", phase="settling", error_code="INTERNAL_ERROR")
            raise
        finally:
            self.metrics.observe(
                "attempt",
                outcome,
                (perf_counter() - started) * 1000,
                engine=lease.plan.solver.engine,
            )
            self.metrics.emit()

    def run(
        self, lease: JobLease, *, queue_timing: QueueTiming | None = None,
        handoff_ms: float | None = None,
    ) -> AnyPublishedResult | AnalysisJob:
        task_started = perf_counter()
        queue_wait_ms = max(0, (datetime.now(UTC) - lease.job.created_at).total_seconds() * 1000)
        if lease.job.kind == "direct_history":
            if self.direct_runner is None:
                raise BackendError("DIRECT_HISTORY_RUNNER_UNAVAILABLE", "Direct history runner is not configured")
            return self.direct_runner.run(lease)
        if lease.job.kind == "material_static":
            if self.material_static_runner is None:
                raise BackendError("MATERIAL_STATIC_RUNNER_UNAVAILABLE", "Material-static execution is not configured")
            return self.material_static_runner.run(lease)
        if lease.job.kind == "unilateral_axial":
            if self.axial_runner is None:
                raise BackendError("UNILATERAL_WORKER_UNAVAILABLE", "Axial runner is not configured")
            return self.axial_runner.run(lease)
        if lease.job.kind == "p_delta":
            if self.pdelta_runner is None:
                raise BackendError("PDELTA_WORKER_UNAVAILABLE", "P-Delta runner is not configured")
            return self.pdelta_runner.run(lease)
        if lease.job.kind == "modal_history":
            if self.history_runner is None:
                raise BackendError("HISTORY_WORKER_UNAVAILABLE", "History runner is not configured")
            return self.history_runner.run(lease)
        if lease.job.kind == "spectrum_export":
            if self.spectrum_export_runner is None:
                raise BackendError("EXPORT_ANALYSIS_UNSUPPORTED", "Spectrum CSV runner unavailable")
            return self.spectrum_export_runner.run(lease)
        if lease.job.kind == "response_spectrum":
            if self.spectrum_runner is None:
                raise BackendError("SPECTRUM_WORKER_UNAVAILABLE", "Spectrum runner not configured")
            return self.spectrum_runner.run(lease)
        if lease.job.kind == "result_export":
            if self.export_runner is None:
                raise BackendError("EXPORT_WORKER_UNAVAILABLE", "Export runner is not configured")
            return self.export_runner.run(lease)
        interval = min(self.heartbeat_seconds, self.jobs.policy.lease_seconds / 3)

        def require_execution(authorization: ExecutionAuthorization) -> None:
            self.jobs.check_execution(authorization)
            self.jobs.plans.require_mesh_available(
                authorization.identity, authorization.project_id, lease.plan
            )

        with LeaseMonitor(self.queue, lease, require_execution, interval) as monitor:
            caps = lease.plan.solver
            installed = self.jobs.plans.registry.require(
                (caps.engine, caps.engine_version, caps.adapter_version)
            )
            if (
                lease.plan.execution is None
                or installed.registration.test_only
                or installed.verification != lease.plan.execution.verification
            ):
                raise BackendError(
                    "PINNED_ENGINE_UNAVAILABLE", "Frozen verification is unavailable"
                )
            authorization = self.queue.execution_authorization(lease.token)
            require_execution(authorization)
            scope = self.jobs.authorization.revalidate(
                authorization.identity, authorization.project_id, "model:read"
            )[1]
            with self.jobs.work(scope) as uow:
                snapshot = uow.revisions.get(scope, lease.job.revision_id)
            if snapshot.content_hash != lease.plan.revision_hash:
                raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen revision differs")
            source_model = CanonicalModel.model_validate(
                json.loads(snapshot.canonical_json)["model"]
            )
            mesh = None
            if lease.plan.execution.mesh is not None:
                inputs = self.jobs.plans.mesh_inputs
                selection = lease.plan.execution.settings.mesh
                if inputs is None or selection is None:
                    raise BackendError(
                        "MESH_SERVICE_UNAVAILABLE", "Frozen mesh input is unavailable"
                    )
                mesh, _, binding = inputs.load(
                    authorization.identity,
                    authorization.project_id,
                    lease.job.revision_id,
                    snapshot.content_hash,
                    source_model,
                    selection,
                )
                if binding != lease.plan.execution.mesh:
                    raise BackendError(
                        "MESH_INTEGRITY_INVALID", "Loaded mesh differs from frozen plan"
                    )
            remaining = min(
                lease.plan.request.wall_time_seconds,
                (lease.deadline_at - datetime.now(UTC)).total_seconds(),
            )
            if remaining <= 0:
                raise BackendError("WALL_TIME_LIMIT", "Attempt deadline already elapsed")
            memory = math.floor(lease.plan.request.memory_mib)
            if memory < 32:
                raise BackendError(
                    "RESOURCE_LIMIT_TOO_SMALL", "Python worker requires at least 32 MiB"
                )
            context = SolveContext(
                model=source_model,
                mesh=mesh,
                plan=lease.plan,
                attempt_id=lease.token.attempt_id,
                result_id=uuid4(),
                limits=ProcessLimits(
                    wall_seconds=remaining,
                    cpu_seconds=remaining,
                    memory_mib=memory,
                    blas_threads=self.blas_threads,
                    output_bytes=self.output_bytes,
                ),
            )
            self.directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="attempt-", dir=self.directory) as temporary:
                private = Path(temporary).resolve()
                if not private.is_relative_to(self.directory):
                    raise BackendError(
                        "WORK_DIRECTORY_INVALID", "Attempt directory escapes worker root"
                    )
                monitor.require_live()

                def progress(event: ProgressEvent) -> None:
                    set_phase(event.phase)
                    monitor.progress(event)
                    log_event(LOGGER, "worker_phase", phase=event.phase)

                input_load_ms = (perf_counter() - task_started) * 1000
                header, measurements = (self.numerical_executor or execute)(
                    context,
                    private / "solve",
                    cancel=lambda: monitor.cancel.is_set() or self.shutdown.is_set(),
                    progress=progress,
                )
                monitor.require_live()
                monitor.progress(ProgressEvent(phase="publishing"))
                set_phase("publishing")
                log_event(LOGGER, "worker_phase", phase="publishing")
                upload_started = perf_counter()
                files: tuple[ArtifactOutput, ArtifactOutput] = (
                    (
                        "fields.bin"
                        if header.fields_encoding in {"fea-indexed-npy/1", "fea-modal-npy/1"}
                        else "fields.jsonl",
                        "result_field",
                        "bin",
                        "application/octet-stream",
                    ),
                    ("raw.json", "diagnostic", "json", "application/json"),
                )

                def stage_output(spec: ArtifactOutput) -> ArtifactDescriptor:
                    filename, kind, format, media_type = spec
                    monitor.require_live()
                    with (private / "solve/output" / filename).open("rb") as source:
                        descriptor = self.artifacts.stage(
                            authorization.identity,
                            authorization.project_id,
                            source,
                            revision_id=lease.job.revision_id,
                            job_id=lease.job.job_id,
                            attempt_id=lease.token.attempt_id,
                            kind=kind,
                            format=format,
                            media_type=media_type,
                        )
                    monitor.require_live()
                    return self.artifacts.verify_staged(
                        authorization.identity, authorization.project_id, descriptor.artifact_id
                    )

                if self.parallel_artifacts:
                    # On failure, wait for any in-flight write before settling the lease.
                    with ThreadPoolExecutor(max_workers=2) as uploads:
                        futures = [
                            uploads.submit(copy_context().run, stage_output, spec) for spec in files
                        ]
                        fields, raw = (future.result() for future in futures)
                else:
                    fields, raw = map(stage_output, files)
                monitor.require_live()
                final_manifest = header.manifest.model_copy(
                    update={"artifacts": (fields.reference(), raw.reference())}
                )
                descriptor = self.artifacts.stage(
                    authorization.identity,
                    authorization.project_id,
                    io.BytesIO(final_manifest.model_dump_json().encode()),
                    revision_id=lease.job.revision_id,
                    job_id=lease.job.job_id,
                    attempt_id=lease.token.attempt_id,
                    kind="result_manifest",
                    format="json",
                    media_type="application/json",
                )
                manifest = self.artifacts.verify_staged(
                    authorization.identity, authorization.project_id, descriptor.artifact_id
                )
                # Cancellation may win before this point. If it arrives after verified
                # staging, the final transaction decides success vs cancellation.
                if monitor.error is not None:
                    raise monitor.error
                measurements = measurements.model_copy(update={
                    "queue_timing": queue_timing,
                    "timings_ms": {
                        **measurements.timings_ms,
                        **({"run_handoff": handoff_ms} if handoff_ms is not None else {}),
                        "queue_wait": queue_wait_ms,
                        "input_load": input_load_ms,
                        "artifact_upload_verify": (perf_counter() - upload_started) * 1000,
                        "worker_before_commit": (perf_counter() - task_started) * 1000,
                    },
                })
                with worker_stage("result_publish"):
                    return self.publisher.publish(
                        lease.token,
                        require_execution,
                        header,
                        measurements,
                        manifest,
                        fields,
                        raw,
                    )
