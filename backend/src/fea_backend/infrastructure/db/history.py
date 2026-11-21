"""Atomic history artifact publication under the existing live lease and budget locks."""

import json

from sqlalchemy import select

from fea_backend.application.jobs.ports import ExecutionCheck
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.history_task import FrozenHistoryTask, HistoryTaskOutput
from fea_backend.domain.jobs import AnalysisJob, LeaseToken
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.artifacts import artifact_record
from fea_backend.infrastructure.db.jobs import charge, job_view, server_now, terminal
from fea_backend.infrastructure.db.mappings import ArtifactRow, AttemptRow, JobRow
from fea_backend.infrastructure.db.queue import PostgresWorkerQueue


class PostgresHistoryPublisher:
    def __init__(self, queue: PostgresWorkerQueue):
        self.queue = queue

    def publish(self, token: LeaseToken, check: ExecutionCheck, artifact: ArtifactDescriptor,
                output: HistoryTaskOutput, receipt: dict) -> AnalysisJob:
        output = HistoryTaskOutput.model_validate(output.model_dump(mode="json"))
        receipt_hash = digest(json.dumps(receipt, sort_keys=True,
                    separators=(",", ":"), allow_nan=False).encode())
        expected_hash = output.index.receipt.checksum if output.index is not None else artifact.checksum
        if (artifact.reference() != output.artifact or receipt_hash != expected_hash
                or (output.index is not None and receipt.get("storage") != "fea-history-index/1")):
            raise BackendError("HISTORY_OUTPUT_INVALID", "History output descriptor differs")
        with self.queue.transaction() as session:
            previous = session.scalar(select(JobRow).where(
                JobRow.id == token.job_id, JobRow.tenant_id == token.tenant_id,
                JobRow.project_id == token.project_id, JobRow.state == "succeeded",
            ))
            if previous is not None:
                attempt = session.get(AttemptRow, token.attempt_id)
                if (previous.kind != "modal_history" or previous.fencing_token != token.fencing_token
                        or attempt is None or attempt.worker_id != token.worker_id
                        or attempt.job_id != previous.id
                        or previous.task_output != output.model_dump(mode="json")):
                    raise BackendError("JOB_OWNERSHIP_LOST", "Committed history owner differs")
                check(self.queue._authorization(previous, self.queue._plan(session, previous)))
                return job_view(previous)
            job, attempt, budgets, _ = self.queue.live(session, token)
            if job.state == "cancel_requested":
                raise BackendError("CANCELLED", "Cancellation committed before history publication")
            check(self.queue._authorization(job, self.queue._plan(session, job)))
            task = FrozenHistoryTask.model_validate(job.task_payload)
            try:
                saved = receipt["result"]
                valid = (
                    receipt["task_hash"] == contract_hash(task) == output.task_hash
                    and receipt["kind"] == "modal_history"
                    and saved["modal_raw_hash"] == output.modal_raw_hash
                    and saved["modal_input_hash"] == task.query.modal.input_hash
                    and saved["settings_hash"] == contract_hash(task.query.settings)
                    and saved["runtime_source_hash"] == task.query.modal.implementation_hash
                    and saved["modal_quality"]["status"] == "passed"
                    and saved["history_quality"]["status"] == "passed"
                )
            except (KeyError, TypeError):
                valid = False
            if (not valid or output.measurements.peak_memory_bytes > task.memory_mib * 1048576
                    or output.measurements.elapsed_ms > task.wall_time_seconds * 1000
                    or output.measurements.cpu_ms > task.wall_time_seconds * 1000):
                raise BackendError("HISTORY_OUTPUT_INVALID", "History result differs from frozen task")
            row = session.scalar(select(ArtifactRow).where(
                ArtifactRow.id == artifact.artifact_id, ArtifactRow.tenant_id == token.tenant_id,
                ArtifactRow.project_id == token.project_id,
            ).with_for_update())
            if (job.kind != "modal_history" or row is None or row.kind != "result_manifest"
                    or row.state != "staged" or artifact_record(row).public() != artifact
                    or row.job_id != job.id or row.attempt_id != attempt.id
                    or row.revision_id != job.revision_id or row.created_by != job.created_by
                    or row.format != "json"):
                raise BackendError("HISTORY_ARTIFACT_INVALID", "History artifact lineage differs")
            now = server_now(session)
            if now >= attempt.deadline_at or now >= attempt.lease_expires_at:
                raise BackendError("JOB_OWNERSHIP_LOST", "History deadline elapsed")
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
