"""Durable spectrum lease -> isolated receipt -> fenced publication."""

import io
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from typing import Protocol

from fea_backend.application.analysis_plans.planner import require_frozen_model
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.ports import ExecutionCheck, WorkerQueue
from fea_backend.application.jobs.service import JobService
from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.execution import ProcessLimits
from fea_backend.domain.jobs import AnalysisJob, JobLease, LeaseToken
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.spectrum import VerifiedSpectrumResult
from fea_backend.domain.spectrum_output import SpectrumTaskOutput
from fea_backend.domain.spectrum_task import FrozenSpectrumTask
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.workers.monitor.lease import LeaseMonitor
from fea_backend.workers.runner.spectrum import execute_saved_spectrum
from fea_backend.workers.runner.spectrum_dependency import resolve_spectrum_dependency


class SpectrumPublisher(Protocol):
    def publish(
        self,
        token: LeaseToken,
        check: ExecutionCheck,
        artifact: ArtifactDescriptor,
        output: SpectrumTaskOutput,
        verified: VerifiedSpectrumResult,
    ) -> AnalysisJob: ...


class SpectrumRunner:
    def __init__(
        self,
        queue: WorkerQueue,
        jobs: JobService,
        artifacts: ArtifactService,
        queries: ModalQueries,
        publisher: SpectrumPublisher,
        directory: Path,
        shutdown: Event,
    ) -> None:
        self.queue, self.jobs, self.artifacts, self.queries = queue, jobs, artifacts, queries
        self.publisher, self.directory, self.shutdown = publisher, directory.resolve(), shutdown

    def run(self, lease: JobLease) -> AnalysisJob:
        if lease.task_payload is None and lease.dependency_payload is not None:
            with LeaseMonitor(
                self.queue,
                lease,
                self.jobs.check_execution,
                min(5, self.jobs.policy.lease_seconds / 3),
            ) as monitor:
                monitor.require_live()
                lease = resolve_spectrum_dependency(self.queue, self.jobs, self.queries, lease)
        task = FrozenSpectrumTask.model_validate(lease.task_payload)
        authorization = self.queue.execution_authorization(lease.token)
        identity, project = authorization.identity, authorization.project_id
        self.jobs.check_execution(authorization)
        policy = self.jobs.plans.limits(lease.token.tenant_id)
        if task.memory_mib > policy.memory_mib or task.wall_time_seconds > policy.wall_time_seconds:
            raise BackendError("PLAN_LIMITS_CHANGED", "Spectrum resources exceed current policy")
        with LeaseMonitor(
            self.queue, lease, self.jobs.check_execution, min(5, self.jobs.policy.lease_seconds / 3)
        ) as monitor:
            scope = self.jobs.authorization.revalidate(identity, project, "model:read")[1]
            with self.jobs.work(scope) as uow:
                snapshot = uow.revisions.get(scope, lease.job.revision_id)
            source = CanonicalModel.model_validate(json.loads(snapshot.canonical_json)["model"])
            execution = lease.plan.execution
            assert execution is not None
            if execution.mesh is not None:
                inputs = self.jobs.plans.mesh_inputs
                if inputs is None or execution.settings.mesh is None:
                    raise BackendError("MESH_SERVICE_UNAVAILABLE", "Frozen mesh required")
                _, source, binding = inputs.load(
                    identity,
                    project,
                    lease.job.revision_id,
                    snapshot.content_hash,
                    source,
                    execution.settings.mesh,
                )
                if binding != execution.mesh:
                    raise BackendError("MESH_INTEGRITY_INVALID", "Spectrum mesh differs")
            model = compile_model(
                source,
                CompileRequest(
                    revision_id=lease.job.revision_id,
                    revision_hash=execution.mesh.analysis_model_hash
                    if execution.mesh
                    else snapshot.content_hash,
                    settings=execution.settings.compiler,
                ),
            ).model
            if model is None:
                raise BackendError("COMPILATION_FAILED", "Frozen spectrum model cannot compile")
            require_frozen_model(lease.plan, model)
            remaining = min(
                task.wall_time_seconds, (lease.deadline_at - datetime.now(UTC)).total_seconds()
            )
            if remaining <= 0:
                raise BackendError("WALL_TIME_LIMIT", "Spectrum attempt expired")
            self.directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="spectrum-", dir=self.directory) as directory:
                verified, measurements = execute_saved_spectrum(
                    self.queries,
                    identity,
                    project,
                    task.source_result_id,
                    task.query,
                    model,
                    ProcessLimits(
                        wall_seconds=remaining,
                        cpu_seconds=remaining,
                        memory_mib=task.memory_mib,
                        output_bytes=min(67108864, self.artifacts.max_bytes),
                    ),
                    Path(directory) / "solve",
                    cancel=lambda: monitor.cancel.is_set() or self.shutdown.is_set(),
                )
                monitor.require_live()
                data = json.dumps(
                    verified.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
                ).encode()
                artifact = self.artifacts.stage(
                    identity,
                    project,
                    io.BytesIO(data),
                    format="json",
                    media_type="application/json",
                    kind="result_manifest",
                    revision_id=lease.job.revision_id,
                    job_id=lease.job.job_id,
                    attempt_id=lease.token.attempt_id,
                )
                artifact = self.artifacts.verify_staged(identity, project, artifact.artifact_id)
                monitor.require_live()
                if self.shutdown.is_set():
                    raise BackendError("CANCELLED", "Worker stopping before publication")
                return self.publisher.publish(
                    lease.token,
                    self.jobs.check_execution,
                    artifact,
                    SpectrumTaskOutput(
                        artifact=artifact.reference(),
                        input_hash=verified.raw.input_hash,
                        modal_raw_hash=verified.raw.modal_raw_hash,
                        measurements=measurements,
                    ),
                    verified,
                )
