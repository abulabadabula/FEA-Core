"""Frozen source model -> isolated material path -> private artifact and fenced publication."""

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
from fea_backend.domain.advanced_tasks import AdvancedTaskContext, StaticPathTask
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.execution import ProcessLimits
from fea_backend.domain.jobs import AnalysisJob, JobLease, LeaseToken
from fea_backend.domain.material_static_task import (
    FrozenMaterialStaticTask, MaterialStaticTaskOutput, MaterialStaticSummary,
)
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import contract_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.advanced3d.common import dependency
from fea_backend.workers.monitor.lease import LeaseMonitor
from fea_backend.workers.runner.advanced import execute_advanced


class MaterialStaticPublisher(Protocol):
    def publish(self, token: LeaseToken, check: ExecutionCheck, artifact: ArtifactDescriptor,
                output: MaterialStaticTaskOutput, summary: MaterialStaticSummary) -> AnalysisJob: ...


class MaterialStaticRunner:
    def __init__(self, queue: WorkerQueue, jobs: JobService, artifacts: ArtifactService,
                 publisher: MaterialStaticPublisher, directory: Path, shutdown: Event):
        self.queue, self.jobs, self.artifacts = queue, jobs, artifacts
        self.publisher, self.directory, self.shutdown = publisher, directory.resolve(), shutdown

    def run(self, lease: JobLease) -> AnalysisJob:
        task = FrozenMaterialStaticTask.model_validate(lease.task_payload)
        execution = lease.plan.execution
        if (execution is None or lease.plan.request.kind != "linear_static"
                or (lease.plan.plan_id, lease.plan.plan_hash, lease.plan.revision_id, execution.compiled_hash)
                != (task.source_plan_id, task.source_plan_hash, task.revision_id, task.compiled_hash)):
            raise BackendError("MATERIAL_STATIC_TASK_INVALID", "Frozen material-static input plan differs")
        authorization = self.queue.execution_authorization(lease.token)
        identity, project = authorization.identity, authorization.project_id
        self.jobs.check_execution(authorization)
        policy = self.jobs.plans.limits(lease.token.tenant_id)
        if task.wall_time_seconds > policy.wall_time_seconds or task.memory_mib > policy.memory_mib:
            raise BackendError("PLAN_LIMITS_CHANGED", "Material-static resources exceed current policy")
        with LeaseMonitor(self.queue, lease, self.jobs.check_execution,
                          min(5, self.jobs.policy.lease_seconds / 3)) as monitor:
            scope = self.jobs.authorization.revalidate(identity, project, "model:read")[1]
            with self.jobs.work(scope) as uow:
                snapshot = uow.revisions.get(scope, lease.job.revision_id)
            source = CanonicalModel.model_validate(json.loads(snapshot.canonical_json)["model"])
            if execution.mesh is not None:
                raise BackendError("MATERIAL_STATIC_MESH_UNSUPPORTED", "Original source topology is required")
            model = compile_model(source, CompileRequest(revision_id=lease.job.revision_id,
                revision_hash=snapshot.content_hash, settings=execution.settings.compiler)).model
            if model is None:
                raise BackendError("COMPILATION_FAILED", "Frozen material-static model cannot compile")
            require_frozen_model(lease.plan, model)
            if len(model.dof_map.entries) > 6000:
                raise BackendError("MATERIAL_STATIC_RESOURCE_LIMIT", "Source DOF budget exceeded")
            remaining = min(task.wall_time_seconds, (lease.deadline_at - datetime.now(UTC)).total_seconds())
            if remaining <= 0:
                raise BackendError("WALL_TIME_LIMIT", "Material-static attempt expired")
            context = AdvancedTaskContext(runtime_source_hash=task.runtime_source_hash,
                task=StaticPathTask(kind="static_path", model=model, settings=task.definition.settings,
                                    production_source=task),
                limits=ProcessLimits(wall_seconds=remaining, cpu_seconds=remaining,
                    memory_mib=task.memory_mib, output_bytes=min(67108864, self.artifacts.max_bytes)))
            self.directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="material-static-", dir=self.directory) as directory:
                solve = Path(directory) / "solve"
                value, measurements = execute_advanced(context, solve,
                    cancel=lambda: monitor.cancel.is_set() or self.shutdown.is_set())
                monitor.require_live()
                try:
                    summary = MaterialStaticSummary.model_validate(value["result"])
                except (KeyError, ValueError) as exc:
                    raise BackendError("MATERIAL_STATIC_OUTPUT_INVALID", "Invalid material-static summary") from exc
                if (summary.source != task
                        or summary.dependency_hash != dependency(model, task.definition.settings)):
                    raise BackendError("MATERIAL_STATIC_OUTPUT_INVALID", "Material-static dependency differs")
                with (solve / "output" / "material-static.json").open("rb") as stream:
                    artifact = self.artifacts.stage(identity, project, stream, format="json",
                        media_type="application/json", kind="result_manifest", revision_id=lease.job.revision_id,
                        job_id=lease.job.job_id, attempt_id=lease.token.attempt_id)
                artifact = self.artifacts.verify_staged(identity, project, artifact.artifact_id)
                if artifact.checksum != summary.artifact_checksum or artifact.byte_length != summary.artifact_bytes:
                    raise BackendError("MATERIAL_STATIC_OUTPUT_INVALID", "Staged material-static artifact differs")
                monitor.require_live()
                if self.shutdown.is_set():
                    raise BackendError("CANCELLED", "Worker stopping before material-static publication")
                return self.publisher.publish(lease.token, self.jobs.check_execution, artifact,
                    MaterialStaticTaskOutput(artifact=artifact.reference(), task_hash=contract_hash(task),
                        receipt_hash=summary.receipt_hash, dependency_hash=summary.dependency_hash,
                        measurements=measurements), summary)
