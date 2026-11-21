"""Fenced Axial-only receipt publication, attempt completion and accounting in one transaction."""

from sqlalchemy import select

from fea_backend.application.jobs.ports import ExecutionCheck
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.jobs import AnalysisJob, LeaseToken
from fea_backend.domain.unilateral_task import FrozenAxialTask, AxialTaskOutput
from fea_backend.domain.unilateral_results import CanonicalAxialReceipt
from fea_backend.domain.serialization import contract_hash
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.artifacts import artifact_record
from fea_backend.infrastructure.db.jobs import charge, job_view, server_now, terminal
from fea_backend.infrastructure.db.mappings import ArtifactRow, AttemptRow, JobRow
from fea_backend.infrastructure.db.queue import PostgresWorkerQueue


class PostgresAxialPublisher:
    def __init__(self, queue: PostgresWorkerQueue):
        self.queue = queue

    def publish(self, token: LeaseToken, check: ExecutionCheck, artifact: ArtifactDescriptor,
                output: AxialTaskOutput, receipt: CanonicalAxialReceipt) -> AnalysisJob:
        receipt = CanonicalAxialReceipt.model_validate(receipt.model_dump(mode="json"))
        output = AxialTaskOutput.model_validate(output.model_dump(mode="json"))
        if (artifact.reference() != output.artifact or artifact.checksum != contract_hash(receipt)
                or output.receipt_hash != artifact.checksum):
            raise BackendError("UNILATERAL_OUTPUT_INVALID", "Axial-only artifact identity differs")
        with self.queue.transaction() as session:
            previous = session.scalar(select(JobRow).where(JobRow.id == token.job_id,
                JobRow.tenant_id == token.tenant_id, JobRow.project_id == token.project_id,
                JobRow.state == "succeeded"))
            if previous is not None:
                attempt = session.get(AttemptRow, token.attempt_id)
                if (previous.kind != "unilateral_axial" or previous.fencing_token != token.fencing_token
                        or attempt is None or attempt.worker_id != token.worker_id
                        or attempt.job_id != previous.id
                        or previous.task_output != output.model_dump(mode="json")):
                    raise BackendError("JOB_OWNERSHIP_LOST", "Committed Axial-only owner differs")
                check(self.queue._authorization(previous, self.queue._plan(session, previous)))
                return job_view(previous)
            job, attempt, budgets, _ = self.queue.live(session, token)
            if job.state == "cancel_requested":
                raise BackendError("CANCELLED", "Cancellation committed before Axial-only publication")
            check(self.queue._authorization(job, self.queue._plan(session, job)))
            task = FrozenAxialTask.model_validate(job.task_payload)
            if (output.task_hash != contract_hash(task) or receipt.settings != task.settings
                    or receipt.runtime_source_hash != task.runtime_source_hash
                    or receipt.compiled_hash != task.compiled_hash
                    or receipt.revision_id != task.revision_id
                    or output.dependency_hash != receipt.dependency_hash
                    or output.axial_input_hash != receipt.axial_input_hash
                    or output.measurements.peak_memory_bytes > task.memory_mib * 1048576
                    or output.measurements.elapsed_ms > task.wall_time_seconds * 1000
                    or output.measurements.cpu_ms > task.wall_time_seconds * 1000):
                raise BackendError("UNILATERAL_OUTPUT_INVALID", "Axial-only receipt differs from frozen task")
            row = session.scalar(select(ArtifactRow).where(ArtifactRow.id == artifact.artifact_id,
                ArtifactRow.tenant_id == token.tenant_id, ArtifactRow.project_id == token.project_id).with_for_update())
            if (job.kind != "unilateral_axial" or row is None or row.kind != "result_manifest" or row.format != "json"
                    or row.state != "staged" or artifact_record(row).public() != artifact
                    or row.job_id != job.id or row.attempt_id != attempt.id
                    or row.revision_id != job.revision_id or row.created_by != job.created_by):
                raise BackendError("UNILATERAL_ARTIFACT_INVALID", "Axial-only artifact lineage differs")
            now = server_now(session)
            if now >= attempt.deadline_at or now >= attempt.lease_expires_at:
                raise BackendError("JOB_OWNERSHIP_LOST", "Axial-only publication deadline elapsed")
            job.task_output = output.model_dump(mode="json")
            session.flush()
            row.state = "published"
            session.flush()
            charge(session, job, attempt, budgets, now)
            job.phase = "publishing"
            attempt.state, attempt.finished_at = "succeeded", now
            terminal(session, job, budgets, "succeeded", "SUCCEEDED", now, attempt.id)
            job.error_code = None
            session.flush()
            return job_view(job)
