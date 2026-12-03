"""One transaction owns fence validation, unique result, artifacts and budget settlement."""

import hashlib
from uuid import UUID

from sqlalchemy import insert, select

from fea_backend.application.jobs.ports import ExecutionCheck
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.execution import (
    AnyPublishedResult,
    AnyResultHeader,
    ModalResultHeader,
    ProcessMeasurements,
    PublishedModalResult,
    PublishedResult,
    parse_published_result,
)
from fea_backend.domain.jobs import LeaseToken
from fea_backend.domain.queries import ResultDescriptor
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.artifacts import artifact_record
from fea_backend.infrastructure.db.jobs import charge, event, ledger, server_now
from fea_backend.infrastructure.db.mappings import (
    ArtifactRow,
    AttemptRow,
    JobRow,
    ResultSetRow,
    ResultTombstoneRow,
)
from fea_backend.infrastructure.db.queue import PostgresWorkerQueue
from fea_backend.infrastructure.db.repositories import ScopedRepository
from fea_backend.postprocessing.modal_inputs import contract_hash


class PostgresResultRepository(ScopedRepository):
    def tombstone(self, result_id: UUID) -> None:
        result = self.get(result_id)
        self.session.execute(
            insert(ResultTombstoneRow).values(
                result_id=result_id,
                tenant_id=self.scope.tenant_id,
                project_id=self.scope.project_id,
                created_by=self.scope.principal_id,
                manifest_id=result.manifest_artifact.artifact_id,
                fields_id=result.fields_artifact.artifact_id,
                raw_id=result.raw_artifact.artifact_id,
            )
        )

    def get(self, result_id: UUID) -> AnyPublishedResult:
        row = self.session.scalar(
            select(ResultSetRow).where(
                ResultSetRow.id == result_id,
                ResultSetRow.tenant_id == self.scope.tenant_id,
                ResultSetRow.project_id == self.scope.project_id,
            )
        )
        if row is None:
            raise self.not_found()
        return parse_published_result(row.payload)

    def for_job(self, job_id: UUID) -> AnyPublishedResult:
        row = self.session.scalar(
            select(ResultSetRow).where(
                ResultSetRow.tenant_id == self.scope.tenant_id,
                ResultSetRow.project_id == self.scope.project_id,
                ResultSetRow.job_id == job_id,
            )
        )
        if row is None:
            raise self.not_found()
        return parse_published_result(row.payload)

    def for_jobs(
        self, revision_id: UUID, job_ids: tuple[UUID, ...]
    ) -> tuple[AnyPublishedResult, ...]:
        payloads = self.session.scalars(
            select(ResultSetRow.payload).where(
                ResultSetRow.tenant_id == self.scope.tenant_id,
                ResultSetRow.project_id == self.scope.project_id,
                ResultSetRow.revision_id == revision_id,
                ResultSetRow.job_id.in_(job_ids),
            )
        )
        return tuple(parse_published_result(payload) for payload in payloads)

    def descriptors_for_jobs(self, job_ids: tuple[UUID, ...]) -> tuple[ResultDescriptor, ...]:
        rows = self.session.execute(
            select(
                ResultSetRow.id,
                ResultSetRow.job_id,
                ResultSetRow.revision_id,
                ResultSetRow.plan_id,
                ResultSetRow.attempt_id,
                ResultSetRow.payload["schema_version"].astext.label("schema_version"),
            ).where(
                ResultSetRow.tenant_id == self.scope.tenant_id,
                ResultSetRow.project_id == self.scope.project_id,
                ResultSetRow.job_id.in_(job_ids),
            )
        )
        return tuple(
            ResultDescriptor(
                result_id=row.id,
                job_id=row.job_id,
                revision_id=row.revision_id,
                plan_id=row.plan_id,
                attempt_id=row.attempt_id,
                analysis=(
                    "modal" if row.schema_version == "fea-modal-result-set/1" else "linear_static"
                ),
            )
            for row in rows
        )


class PostgresResultPublisher:
    def __init__(self, queue: PostgresWorkerQueue) -> None:
        self.queue = queue

    def publish(
        self,
        token: LeaseToken,
        check: ExecutionCheck,
        header: AnyResultHeader,
        measurements: ProcessMeasurements,
        manifest: ArtifactDescriptor,
        fields: ArtifactDescriptor,
        raw: ArtifactDescriptor,
    ) -> AnyPublishedResult:
        final_manifest = header.manifest.model_copy(
            update={"artifacts": (fields.reference(), raw.reference())}
        )
        expected_manifest = (
            "sha256:" + hashlib.sha256(final_manifest.model_dump_json().encode()).hexdigest()
        )
        if (
            header.quality == "failed"
            or measurements.error_code is not None
            or measurements.exit_code != 0
            or manifest.checksum != expected_manifest
        ):
            raise BackendError("RESULT_INTEGRITY_INVALID", "Verified result manifest required")
        with self.queue.transaction() as session:
            # A replay after a lost COMMIT acknowledgement may return only the
            # same committed result. It can never replace content or ownership.
            existing = session.scalar(
                select(ResultSetRow).where(
                    ResultSetRow.job_id == token.job_id,
                    ResultSetRow.tenant_id == token.tenant_id,
                    ResultSetRow.project_id == token.project_id,
                )
            )
            if existing is not None:
                value = parse_published_result(existing.payload)
                job = session.get(JobRow, token.job_id)
                attempt = session.get(AttemptRow, token.attempt_id)
                if job is None or attempt is None or attempt.worker_id != token.worker_id:
                    raise BackendError("JOB_OWNERSHIP_LOST", "Committed owner differs")
                check(self.queue._authorization(job, self.queue._plan(session, job)))
                if (
                    value.attempt_id == token.attempt_id
                    and value.fencing_token == token.fencing_token
                    and value.header == header
                    and value.measurements == measurements
                    and value.manifest_artifact == manifest.reference()
                    and value.fields_artifact == fields.reference()
                    and value.raw_artifact == raw.reference()
                ):
                    return value
                raise BackendError("JOB_OWNERSHIP_LOST", "Result already belongs to another commit")
            job, attempt, budgets, _ = self.queue.live(session, token)
            # live() also permits cancel_requested for heartbeats and cancellation
            # acknowledgement. Publication must reject it under the same job lock:
            # a cancellation committed before this transaction wins the race.
            if job.state == "cancel_requested":
                raise BackendError("CANCELLED", "Cancellation committed before result publication")
            plan = self.queue._plan(session, job)
            check(self.queue._authorization(job, plan))
            now = server_now(session)
            if now >= attempt.lease_expires_at or now >= attempt.deadline_at:
                raise BackendError("JOB_OWNERSHIP_LOST", "Lease expired before publication")
            if (
                (header.manifest.revision_id, header.manifest.plan_id, header.manifest.attempt_id)
                != (job.revision_id, job.plan_id, attempt.id)
                or header.normalization.plan_hash != job.plan_hash
                or header.normalization.revision_hash != plan.revision_hash
                or plan.execution is None
                or header.normalization.compiled_hash != plan.execution.compiled_hash
                or (isinstance(header, ModalResultHeader) != (plan.request.kind == "modal"))
                or (
                    isinstance(header, ModalResultHeader)
                    and (
                        plan.execution.modal is None
                        or header.normalization.quality.input_hash
                        != contract_hash(plan.execution.modal)
                        or header.normalization.implementation_hash
                        != plan.execution.modal.runtime_source_hash
                    )
                )
            ):
                raise BackendError(
                    "RESULT_INTEGRITY_INVALID", "Result differs from frozen execution"
                )
            # Lock exact immutable metadata; no blob I/O or numeric work in here.
            rows = []
            for descriptor, kind in (
                (manifest, "result_manifest"),
                (fields, "result_field"),
                (raw, "diagnostic"),
            ):
                row = session.scalar(
                    select(ArtifactRow)
                    .where(
                        ArtifactRow.id == descriptor.artifact_id,
                        ArtifactRow.tenant_id == token.tenant_id,
                        ArtifactRow.project_id == token.project_id,
                    )
                    .with_for_update()
                )
                if (
                    row is None
                    or artifact_record(row).public() != descriptor
                    or row.state != "staged"
                    or row.kind != kind
                    or row.job_id != job.id
                    or row.attempt_id != attempt.id
                    or row.revision_id != job.revision_id
                    or row.created_by != job.created_by
                ):
                    raise BackendError("RESULT_ARTIFACT_INVALID", "Staged artifact lineage differs")
                rows.append(row)
            payload = dict(
                result_id=header.manifest.result_id,
                tenant_id=token.tenant_id,
                project_id=token.project_id,
                job_id=job.id,
                attempt_id=attempt.id,
                revision_id=job.revision_id,
                plan_id=job.plan_id,
                fencing_token=token.fencing_token,
                quality=header.quality,
                fields_encoding=header.fields_encoding,
                manifest=header.manifest.model_copy(
                    update={"artifacts": (fields.reference(), raw.reference())}
                ),
                manifest_artifact=manifest.reference(),
                fields_artifact=fields.reference(),
                raw_artifact=raw.reference(),
                header=header,
                measurements=measurements,
                created_at=now,
            )
            value = (
                PublishedModalResult.model_validate(payload)
                if isinstance(header, ModalResultHeader)
                else PublishedResult.model_validate(payload)
            )
            session.add(
                ResultSetRow(
                    id=value.result_id,
                    tenant_id=token.tenant_id,
                    project_id=token.project_id,
                    job_id=job.id,
                    revision_id=job.revision_id,
                    plan_id=job.plan_id,
                    attempt_id=attempt.id,
                    fencing_token=token.fencing_token,
                    quality=value.quality,
                    manifest_id=manifest.artifact_id,
                    fields_id=fields.artifact_id,
                    raw_id=raw.artifact_id,
                    payload=value.model_dump(mode="json"),
                    created_at=now,
                )
            )
            session.flush()  # insert validates live fence before any artifact becomes published
            for row in rows:
                row.state = "published"
            session.flush()
            charge(session, job, attempt, budgets, now)
            job.phase = "publishing"
            attempt.state, attempt.finished_at, attempt.error_code = "succeeded", now, None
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
            return value
