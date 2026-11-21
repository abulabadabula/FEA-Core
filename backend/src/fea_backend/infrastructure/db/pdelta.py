"""Fenced P-Delta receipt publication, attempt completion and accounting in one transaction."""

from sqlalchemy import select

from fea_backend.application.jobs.ports import ExecutionCheck
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.jobs import AnalysisJob, LeaseToken
from fea_backend.domain.pdelta_task import FrozenPDeltaTask, PDeltaReceipt, PDeltaTaskOutput
from fea_backend.domain.serialization import contract_hash
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.artifacts import artifact_record
from fea_backend.infrastructure.db.jobs import charge, job_view, server_now, terminal
from fea_backend.infrastructure.db.mappings import ArtifactRow, AttemptRow, JobRow
from fea_backend.infrastructure.db.queue import PostgresWorkerQueue


class PostgresPDeltaPublisher:
    def __init__(self, queue: PostgresWorkerQueue):
        self.queue = queue

    def publish(self, token: LeaseToken, check: ExecutionCheck, artifact: ArtifactDescriptor,
                output: PDeltaTaskOutput, receipt: PDeltaReceipt) -> AnalysisJob:
        receipt = PDeltaReceipt.model_validate(receipt.model_dump(mode="json"))
        output = PDeltaTaskOutput.model_validate(output.model_dump(mode="json"))
        if (artifact.reference() != output.artifact or artifact.checksum != contract_hash(receipt)
                or output.receipt_hash != artifact.checksum
                or (output.index is not None and (
                    tuple(c.case_id for c in output.index.cases) != receipt.settings.case_ids
                    or any(c.responses != len(r.values) or c.iterations != len(r.history) or (c.dofs is not None and c.dofs != len(r.displacements))
                           for c, r in zip(output.index.cases, receipt.results))))):
            raise BackendError("PDELTA_OUTPUT_INVALID", "P-Delta artifact identity differs")
        from fea_backend.domain.pdelta_task import PDeltaMemberPage, PDeltaResponseRow
        for member in output.members:
            for result in receipt.results:
                PDeltaMemberPage(job_id=token.job_id, revision_id=artifact.revision_id,
                    compiled_hash=receipt.compiled_hash, artifact_checksum=artifact.checksum,
                    case_id=result.case_id, member=member, rows=tuple(PDeltaResponseRow(index=i,
                        channel=result.channels[i], value=result.values[i])
                        for i in range(member.response_start, member.response_start + 12)))
        if output.geometry is not None:
            keys = receipt.dof_keys
            if any(index < 0 or index >= len(keys) or keys[index] != (node.source_id, dof)
                   for node in output.geometry.nodes
                   for index, dof in zip(node.translation_indices, ("UX", "UY", "UZ"))):
                raise BackendError("PDELTA_OUTPUT_INVALID", "Frozen geometry DOF binding differs")
        with self.queue.transaction() as session:
            previous = session.scalar(select(JobRow).where(JobRow.id == token.job_id,
                JobRow.tenant_id == token.tenant_id, JobRow.project_id == token.project_id,
                JobRow.state == "succeeded"))
            if previous is not None:
                attempt = session.get(AttemptRow, token.attempt_id)
                if (previous.kind != "p_delta" or previous.fencing_token != token.fencing_token
                        or attempt is None or attempt.worker_id != token.worker_id
                        or attempt.job_id != previous.id
                        or previous.task_output != output.model_dump(mode="json")):
                    raise BackendError("JOB_OWNERSHIP_LOST", "Committed P-Delta owner differs")
                check(self.queue._authorization(previous, self.queue._plan(session, previous)))
                return job_view(previous)
            job, attempt, budgets, _ = self.queue.live(session, token)
            if job.state == "cancel_requested":
                raise BackendError("CANCELLED", "Cancellation committed before P-Delta publication")
            check(self.queue._authorization(job, self.queue._plan(session, job)))
            task = FrozenPDeltaTask.model_validate(job.task_payload)
            if (output.task_hash != contract_hash(task) or receipt.settings != task.settings
                    or receipt.runtime_source_hash != task.runtime_source_hash
                    or receipt.compiled_hash != task.compiled_hash
                    or output.measurements.peak_memory_bytes > task.memory_mib * 1048576
                    or output.measurements.elapsed_ms > task.wall_time_seconds * 1000
                    or output.measurements.cpu_ms > task.wall_time_seconds * 1000):
                raise BackendError("PDELTA_OUTPUT_INVALID", "P-Delta receipt differs from frozen task")
            row = session.scalar(select(ArtifactRow).where(ArtifactRow.id == artifact.artifact_id,
                ArtifactRow.tenant_id == token.tenant_id, ArtifactRow.project_id == token.project_id).with_for_update())
            if (job.kind != "p_delta" or row is None or row.kind != "result_manifest" or row.format != "json"
                    or row.state != "staged" or artifact_record(row).public() != artifact
                    or row.job_id != job.id or row.attempt_id != attempt.id
                    or row.revision_id != job.revision_id or row.created_by != job.created_by):
                raise BackendError("PDELTA_ARTIFACT_INVALID", "P-Delta artifact lineage differs")
            now = server_now(session)
            if now >= attempt.deadline_at or now >= attempt.lease_expires_at:
                raise BackendError("JOB_OWNERSHIP_LOST", "P-Delta publication deadline elapsed")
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
