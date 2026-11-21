"""Frozen modal parent -> isolated history -> fenced artifact publication."""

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
from fea_backend.application.result_queries.history_parent import load_history_parent, review_history
from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.advanced_tasks import AdvancedTaskContext, SavedHistoryTask
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.execution import ProcessLimits
from fea_backend.domain.history_task import FrozenHistoryTask, HistoryTaskOutput
from fea_backend.domain.history_index import HistoryArtifactIndex
from fea_backend.domain.jobs import AnalysisJob, JobLease, LeaseToken
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import contract_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.workers.monitor.lease import LeaseMonitor
from fea_backend.workers.runner.advanced import execute_advanced


class HistoryPublisher(Protocol):
    def publish(self, token: LeaseToken, check: ExecutionCheck, artifact: ArtifactDescriptor,
                output: HistoryTaskOutput, receipt: dict) -> AnalysisJob: ...


class HistoryRunner:
    def __init__(self, queue: WorkerQueue, jobs: JobService, artifacts: ArtifactService,
                 queries: ModalQueries, publisher: HistoryPublisher, directory: Path, shutdown: Event):
        self.queue, self.jobs, self.artifacts, self.queries = queue, jobs, artifacts, queries
        self.publisher, self.directory, self.shutdown = publisher, directory.resolve(), shutdown

    def run(self, lease: JobLease) -> AnalysisJob:
        task = FrozenHistoryTask.model_validate(lease.task_payload)
        authorization = self.queue.execution_authorization(lease.token)
        identity, project = authorization.identity, authorization.project_id
        self.jobs.check_execution(authorization)
        limits = self.jobs.plans.limits(lease.token.tenant_id)
        if task.memory_mib > limits.memory_mib or task.wall_time_seconds > limits.wall_time_seconds:
            raise BackendError("PLAN_LIMITS_CHANGED", "History resources exceed current policy")
        with LeaseMonitor(self.queue, lease, self.jobs.check_execution,
                          min(5, self.jobs.policy.lease_seconds / 3)) as monitor:
            scope = self.jobs.authorization.revalidate(identity, project, "model:read")[1]
            with self.jobs.work(scope) as uow:
                snapshot = uow.revisions.get(scope, lease.job.revision_id)
            source = CanonicalModel.model_validate(json.loads(snapshot.canonical_json)["model"])
            execution = lease.plan.execution
            assert execution is not None
            if execution.mesh is not None:
                inputs = self.jobs.plans.mesh_inputs
                if inputs is None or execution.settings.mesh is None:
                    raise BackendError("MESH_SERVICE_UNAVAILABLE", "Frozen history mesh required")
                _, source, binding = inputs.load(identity, project, lease.job.revision_id,
                    snapshot.content_hash, source, execution.settings.mesh)
                if binding != execution.mesh:
                    raise BackendError("MESH_INTEGRITY_INVALID", "History mesh differs")
            model = compile_model(source, CompileRequest(
                revision_id=lease.job.revision_id,
                revision_hash=execution.mesh.analysis_model_hash if execution.mesh else snapshot.content_hash,
                settings=execution.settings.compiler,
            )).model
            if model is None:
                raise BackendError("COMPILATION_FAILED", "Frozen history model cannot compile")
            require_frozen_model(lease.plan, model)
            review = review_history(self.queries, identity, project, task.source_result_id, task.query)
            if (review.source_manifest_checksum != task.source_manifest_checksum
                    or review.source_raw_checksum != task.source_raw_checksum):
                raise BackendError("HISTORY_DEPENDENCY_INVALID", "History parent differs")
            frozen, raw = load_history_parent(self.queries, identity, project, task.source_result_id, task.query)
            remaining = min(task.wall_time_seconds, (lease.deadline_at - datetime.now(UTC)).total_seconds())
            if remaining <= 0:
                raise BackendError("WALL_TIME_LIMIT", "History attempt expired")
            context = AdvancedTaskContext(
                runtime_source_hash=task.query.modal.implementation_hash,
                task=SavedHistoryTask(kind="modal_history", model=model, frozen_modal=frozen,
                                      modal_raw=raw, settings=task.query.settings,
                                      durable_task_hash=contract_hash(task)),
                limits=ProcessLimits(wall_seconds=remaining, cpu_seconds=remaining,
                    memory_mib=task.memory_mib, output_bytes=min(67108864, self.artifacts.max_bytes)),
            )
            self.directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="history-", dir=self.directory) as directory:
                receipt, measurements = execute_advanced(context, Path(directory) / "solve",
                    cancel=lambda: monitor.cancel.is_set() or self.shutdown.is_set())
                monitor.require_live()
                if review_history(self.queries, identity, project, task.source_result_id, task.query) != review:
                    raise BackendError("HISTORY_DEPENDENCY_INVALID", "History parent changed")
                index = HistoryArtifactIndex.model_validate(receipt.pop("history_index"))
                compact = receipt
                target = Path(directory) / "solve" / "output" / "history.json"
                with target.open("rb") as stream:
                    artifact = self.artifacts.stage(identity, project, stream, format="json",
                        media_type="application/json", kind="result_manifest", revision_id=lease.job.revision_id,
                        job_id=lease.job.job_id, attempt_id=lease.token.attempt_id)
                artifact = self.artifacts.verify_staged(identity, project, artifact.artifact_id)
                if artifact.checksum != index.artifact_checksum or artifact.byte_length != index.artifact_bytes:
                    raise BackendError("HISTORY_OUTPUT_INVALID", "Staged history differs from child artifact")
                monitor.require_live()
                if self.shutdown.is_set():
                    raise BackendError("CANCELLED", "Worker stopping before history publication")
                return self.publisher.publish(lease.token, self.jobs.check_execution, artifact,
                    HistoryTaskOutput(artifact=artifact.reference(), task_hash=contract_hash(task),
                                      modal_raw_hash=contract_hash(raw), measurements=measurements, index=index), compact)
