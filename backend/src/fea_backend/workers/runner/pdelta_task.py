"""Frozen source revision -> isolated native EB iteration -> atomic distinct P-Delta publication."""

import json
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from typing import Any, Protocol
from uuid import UUID

from fea_backend.application.analysis_plans.planner import require_frozen_model
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.ports import ExecutionCheck, WorkerQueue
from fea_backend.application.jobs.service import JobService
from fea_backend.domain.advanced_tasks import AdvancedTaskContext, PDeltaTask
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.execution import ProcessLimits, ProcessMeasurements
from fea_backend.domain.jobs import AnalysisJob, JobLease, LeaseToken
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.pdelta_task import FrozenPDeltaTask, PDeltaReceipt, PDeltaTaskOutput
from fea_backend.domain.serialization import contract_hash
from fea_backend.errors import BackendError
from fea_backend.telemetry import worker_stage
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.postprocessing.pdelta_index import write_pdelta_artifact
from fea_backend.domain.direct_history_task import DirectGeometry, DirectGeometryNode
from fea_backend.domain.pdelta_members import PDeltaMemberGeometry, COMPONENTS
from fea_backend.workers.monitor.lease import LeaseMonitor
from fea_backend.workers.runner.advanced import execute_advanced


class PDeltaPublisher(Protocol):
    def publish(self, token: LeaseToken, check: ExecutionCheck, artifact: ArtifactDescriptor,
                output: PDeltaTaskOutput, receipt: PDeltaReceipt) -> AnalysisJob: ...


class PDeltaExecutor(Protocol):
    def __call__(self, context: AdvancedTaskContext, directory: Path,
                 cancel: Callable[[], bool], attempt_id: UUID) -> tuple[dict[str, Any], ProcessMeasurements]: ...


class PDeltaRunner:
    def __init__(self, queue: WorkerQueue, jobs: JobService, artifacts: ArtifactService,
                 publisher: PDeltaPublisher, directory: Path, shutdown: Event, *,
                 executor: PDeltaExecutor | None = None, output_bytes: int = 67108864):
        self.queue, self.jobs, self.artifacts = queue, jobs, artifacts
        self.publisher, self.directory, self.shutdown = publisher, directory.resolve(), shutdown
        self.executor, self.output_bytes = executor, min(output_bytes, artifacts.max_bytes)

    def run(self, lease: JobLease) -> AnalysisJob:
        task = FrozenPDeltaTask.model_validate(lease.task_payload)
        execution = lease.plan.execution
        if (execution is None or lease.plan.request.kind != "linear_static"
                or (lease.plan.plan_id, lease.plan.plan_hash, lease.plan.revision_id, execution.compiled_hash)
                != (task.source_plan_id, task.source_plan_hash, task.revision_id, task.compiled_hash)):
            raise BackendError("PDELTA_TASK_INVALID", "Frozen P-Delta model/load plan differs")
        authorization = self.queue.execution_authorization(lease.token)
        identity, project = authorization.identity, authorization.project_id
        self.jobs.check_execution(authorization)
        policy = self.jobs.plans.limits(lease.token.tenant_id)
        if task.wall_time_seconds > policy.wall_time_seconds or task.memory_mib > policy.memory_mib:
            raise BackendError("PLAN_LIMITS_CHANGED", "P-Delta resources exceed current policy")
        with LeaseMonitor(self.queue, lease, self.jobs.check_execution,
                          min(5, self.jobs.policy.lease_seconds / 3)) as monitor:
            scope = self.jobs.authorization.revalidate(identity, project, "model:read")[1]
            with self.jobs.work(scope) as uow:
                snapshot = uow.revisions.get(scope, lease.job.revision_id)
            source = CanonicalModel.model_validate(json.loads(snapshot.canonical_json)["model"])
            if execution.mesh is not None:
                inputs = self.jobs.plans.mesh_inputs
                if inputs is None or execution.settings.mesh is None:
                    raise BackendError("MESH_SERVICE_UNAVAILABLE", "Frozen mesh required")
                _, source, binding = inputs.load(identity, project, lease.job.revision_id,
                    snapshot.content_hash, source, execution.settings.mesh)
                if binding != execution.mesh:
                    raise BackendError("MESH_INTEGRITY_INVALID", "P-Delta mesh differs")
            model = compile_model(source, CompileRequest(revision_id=lease.job.revision_id,
                revision_hash=execution.mesh.analysis_model_hash if execution.mesh else snapshot.content_hash,
                settings=execution.settings.compiler)).model
            if model is None:
                raise BackendError("COMPILATION_FAILED", "Frozen P-Delta model cannot compile")
            require_frozen_model(lease.plan, model)
            if len(model.dof_map.entries) > 6000 or len(model.elements) > 2000:
                raise BackendError("PDELTA_RESOURCE_LIMIT", "Compiled P-Delta profile exceeds physical limits")
            remaining = min(task.wall_time_seconds, (lease.deadline_at - datetime.now(UTC)).total_seconds())
            if remaining <= 0:
                raise BackendError("WALL_TIME_LIMIT", "P-Delta attempt expired")
            context = AdvancedTaskContext(runtime_source_hash=task.runtime_source_hash,
                task=PDeltaTask(kind="p_delta", model=model, settings=task.settings, production_source=task),
                limits=ProcessLimits(wall_seconds=remaining, cpu_seconds=remaining,
                    memory_mib=task.memory_mib, output_bytes=self.output_bytes))
            self.directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="pdelta-", dir=self.directory) as directory:
                solve_dir = Path(directory) / "solve"

                def cancelled() -> bool:
                    return monitor.cancel.is_set() or self.shutdown.is_set()

                value, measurements = (
                    self.executor(context, solve_dir, cancelled, lease.token.attempt_id)
                    if self.executor is not None else execute_advanced(context, solve_dir, cancelled)
                )
                monitor.require_live()
                try:
                    receipt = PDeltaReceipt.model_validate(value["result"])
                except ValueError as exc:
                    raise BackendError("PDELTA_OUTPUT_INVALID", "Invalid P-Delta child receipt") from exc
                if (receipt.settings != task.settings or receipt.compiled_hash != task.compiled_hash
                        or receipt.runtime_source_hash != task.runtime_source_hash):
                    raise BackendError("PDELTA_OUTPUT_INVALID", "P-Delta child binding differs")
                geometry = DirectGeometry(nodes=tuple(DirectGeometryNode(analysis_id=node.analysis_id,
                    source_id=node.source_id, coordinates=node.coordinates,
                    translation_indices=tuple(next(i for i in node.dof_indices if model.dof_map.entries[i].dof == dof)
                                              for dof in ("UX", "UY", "UZ"))) for node in model.nodes),
                    edges=tuple((e.node_indices[0], e.node_indices[-1]) for e in model.elements))
                channels = receipt.results[0].channels
                starts = {}
                for i, channel in enumerate(channels):
                    if channel.field == "member_generalized_end_action" and channel.component == COMPONENTS[0]:
                        key = (channel.entity_id, channel.analysis_entity_id)
                        if key in starts:
                            raise BackendError("PDELTA_OUTPUT_INVALID", "Ambiguous member end-action mapping")
                        starts[key] = i
                if any((e.source_id, e.analysis_id) not in starts for e in model.elements):
                    raise BackendError("PDELTA_OUTPUT_INVALID", "Missing compiled member action mapping")
                members = tuple(PDeltaMemberGeometry(analysis_id=e.analysis_id, source_id=e.source_id,
                    node_indices=(e.node_indices[0], e.node_indices[-1]), local_axes=e.local_axes,
                    response_start=starts[(e.source_id, e.analysis_id)]) for e in model.elements)
                target = Path(directory) / "pdelta.json"
                def require_live() -> None:
                    monitor.require_live()
                    if self.shutdown.is_set():
                        raise BackendError("CANCELLED", "Worker stopping during P-Delta packaging")
                index = write_pdelta_artifact(receipt, target, context.limits.output_bytes, require_live)
                if index.artifact_checksum != contract_hash(receipt):
                    raise BackendError("PDELTA_OUTPUT_INVALID", "Indexed receipt bytes differ")
                with target.open("rb") as stream:
                    artifact = self.artifacts.stage(identity, project, stream, format="json",
                        media_type="application/json", kind="result_manifest", revision_id=lease.job.revision_id,
                        job_id=lease.job.job_id, attempt_id=lease.token.attempt_id)
                artifact = self.artifacts.verify_staged(identity, project, artifact.artifact_id)
                monitor.require_live()
                if self.shutdown.is_set():
                    raise BackendError("CANCELLED", "Worker stopping before P-Delta publication")
                output = PDeltaTaskOutput(
                    artifact=artifact.reference(), task_hash=contract_hash(task),
                    receipt_hash=contract_hash(receipt), measurements=measurements,
                    index=index, geometry=geometry, members=members,
                )
                if self.executor is not None and (
                    index.artifact_bytes + len(output.model_dump_json().encode()) > self.output_bytes
                ):
                    raise BackendError("OUTPUT_LIMIT", "P-Delta result and index exceed the cloud output limit")
                with worker_stage("result_publish"):
                    return self.publisher.publish(lease.token, self.jobs.check_execution, artifact, output, receipt)
