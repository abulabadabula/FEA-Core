"""Export artifact, receipt, terminal state and accounting commit together."""

from sqlalchemy import select

from fea_backend.application.jobs.ports import ExecutionCheck
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.exports import ExportOutput
from fea_backend.domain.jobs import AnalysisJob, LeaseToken
from fea_backend.domain.spectrum_exports import SpectrumExportOutput
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.artifacts import artifact_record
from fea_backend.infrastructure.db.jobs import charge, event, job_view, ledger, server_now
from fea_backend.infrastructure.db.mappings import ArtifactRow, AttemptRow, JobRow
from fea_backend.infrastructure.db.queue import PostgresWorkerQueue


class PostgresExportPublisher:
    def __init__(self, queue: PostgresWorkerQueue) -> None:
        self.queue = queue

    def publish(
        self,
        token: LeaseToken,
        check: ExecutionCheck,
        artifact: ArtifactDescriptor,
        output: ExportOutput | SpectrumExportOutput,
    ) -> AnalysisJob:
        expected_kind = (
            "spectrum_export" if isinstance(output, SpectrumExportOutput) else "result_export"
        )
        if isinstance(output, SpectrumExportOutput) and (
            output.conversion.export_job_id != token.job_id
            or output.conversion.export_attempt_id != token.attempt_id
        ):
            raise BackendError("EXPORT_INTEGRITY_INVALID", "Conversion attempt differs")
        if artifact.reference() != output.artifact:
            raise BackendError("EXPORT_INTEGRITY_INVALID", "Output descriptor differs")
        with self.queue.transaction() as session:
            # Do not put an unlocked running row in this Session's identity map:
            # a heartbeat can advance its sequence before live() obtains the lock.
            previous = session.scalar(
                select(JobRow).where(
                    JobRow.id == token.job_id,
                    JobRow.tenant_id == token.tenant_id,
                    JobRow.project_id == token.project_id,
                    JobRow.state == "succeeded",
                )
            )
            if previous is not None:
                attempt = session.get(AttemptRow, token.attempt_id)
                if (
                    previous.kind != expected_kind
                    or previous.fencing_token != token.fencing_token
                    or attempt is None
                    or attempt.worker_id != token.worker_id
                    or attempt.job_id != previous.id
                    or previous.tenant_id != token.tenant_id
                    or previous.project_id != token.project_id
                    or previous.task_output != output.model_dump(mode="json")
                ):
                    raise BackendError("JOB_OWNERSHIP_LOST", "Committed export owner differs")
                check(self.queue._authorization(previous, self.queue._plan(session, previous)))
                return job_view(previous)
            job, attempt, budgets, _ = self.queue.live(session, token)
            if job.state == "cancel_requested":
                raise BackendError("CANCELLED", "Cancellation committed before export publication")
            check(self.queue._authorization(job, self.queue._plan(session, job)))
            row = session.scalar(
                select(ArtifactRow)
                .where(
                    ArtifactRow.id == artifact.artifact_id,
                    ArtifactRow.tenant_id == token.tenant_id,
                    ArtifactRow.project_id == token.project_id,
                )
                .with_for_update()
            )
            if (
                job.kind != expected_kind
                or row is None
                or row.kind != "result_export"
                or row.state != "staged"
                or artifact_record(row).public() != artifact
                or row.job_id != job.id
                or row.attempt_id != attempt.id
                or row.revision_id != job.revision_id
                or row.created_by != job.created_by
                or job.task_payload is None
                or row.format != job.task_payload["request"]["format"]
            ):
                raise BackendError("EXPORT_ARTIFACT_INVALID", "Export lineage differs")
            now = server_now(session)
            if now >= attempt.deadline_at or now >= attempt.lease_expires_at:
                raise BackendError("JOB_OWNERSHIP_LOST", "Export deadline elapsed")
            job.task_output = output.model_dump(mode="json")
            session.flush()
            row.state = "published"
            session.flush()
            charge(session, job, attempt, budgets, now)
            job.phase = "publishing"
            attempt.state, attempt.finished_at = "succeeded", now
            refund = job.reserved_ms
            for budget in budgets:
                budget.reserved_ms -= refund
                budget.open_count -= 1
            job.reserved_ms = 0
            job.state, job.finished_at, job.active_attempt_id, job.error_code = (
                "succeeded",
                now,
                None,
                None,
            )
            if refund:
                ledger(session, job, "REFUND", -refund, 0, now, attempt.id)
            event(session, job, "SUCCEEDED", now, attempt.id)
            session.flush()
            return job_view(job)
