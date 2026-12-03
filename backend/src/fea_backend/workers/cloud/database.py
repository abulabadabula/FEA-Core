"""Explicit cloud transactions; ordinary Windows repositories never call these."""

import json
from datetime import timedelta
from typing import Any, Self
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from fea_backend.application.jobs.ports import ExecutionCheck
from fea_backend.domain.analysis_runs import LOGIN_CLEANED, LOGIN_CLEANUP_PENDING
from fea_backend.domain.jobs import AnalysisJob, JobLease
from fea_backend.domain.pdelta_task import PDeltaStatus
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.job_mappings import AttemptRow, JobRow
from fea_backend.infrastructure.db.jobs import (
    PostgresJobRepository,
    event,
    lock_budgets,
    server_now,
    terminal,
)
from fea_backend.infrastructure.db.queue import PostgresWorkerQueue
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork


class CloudClaimContention(BackendError):
    """The short-lived claim transaction currently holds the advisory lock."""

    def __init__(self) -> None:
        super().__init__("CLOUD_BUSY", "Cloud consumer is occupied")


class CloudSandboxHeld(BackendError):
    """Another attempt has a durable Sandbox hold."""

    def __init__(self) -> None:
        super().__init__("CLOUD_BUSY", "Sandbox cleanup or expiry is pending")


class CloudJobRepository(PostgresJobRepository):
    def prepare_delivery(self, job_id: UUID) -> tuple[int, int] | None:
        value = self.session.scalar(text("SELECT fea.free_cloud_delivery(:job)"), {"job": job_id})
        return (int(value["generation"]), int(value["round"])) if value else None

    def compute_status(self) -> dict[str, Any]:
        return dict(self.session.scalar(text("SELECT fea.free_cloud_status()")) or {})

    def pdelta_result_jobs(self, ids: tuple[UUID, ...]) -> tuple[UUID, ...]:
        return tuple(self.session.scalars(text("""
            SELECT j.id FROM fea.analysis_jobs j
            WHERE j.id=ANY(:ids) AND j.tenant_id=:tenant AND j.project_id=:project
              AND j.kind='p_delta' AND j.state='succeeded'
              AND fea.pdelta_artifact_visible(j.id)
            ORDER BY j.id
        """), {"ids": list(ids), "tenant": self.scope.tenant_id, "project": self.scope.project_id}))

    def pdelta_status(self, job_id: UUID) -> PDeltaStatus:
        value = super().pdelta_status(job_id)
        if value.output is not None and not self.pdelta_result_jobs((job_id,)):
            return value.model_copy(update={"output": None})
        return value

    def model_pdelta_candidates(self, model: UUID) -> tuple[UUID, ...]:
        return tuple(self.session.scalars(text("""
            SELECT j.id FROM fea.analysis_jobs j
            JOIN fea.model_revisions r ON r.id=j.revision_id AND r.project_id=j.project_id
                AND r.tenant_id=j.tenant_id AND r.model_id=:model
            WHERE j.tenant_id=:tenant AND j.project_id=:project AND j.created_by=:owner
                AND j.kind='p_delta' AND j.state IN ('queued','retry_wait','running','cancel_requested')
            ORDER BY j.created_at LIMIT 20
        """), {"model": model, "tenant": self.scope.tenant_id, "project": self.scope.project_id,
                "owner": self.scope.principal_id}))

    def tombstone_pdelta_result(self, job_id: UUID) -> None:
        job = self._row(job_id, locked=True)
        if job.kind != "p_delta" or job.state != "succeeded":
            raise self.not_found()
        self.session.execute(text("""
            INSERT INTO fea.pdelta_result_tombstones (job_id,tenant_id,project_id,deleted_by)
            VALUES (:job,:tenant,:project,:principal)
            ON CONFLICT (job_id) DO NOTHING
        """), {"job": job_id, "tenant": self.scope.tenant_id, "project": self.scope.project_id,
                "principal": self.scope.principal_id})

    def submit(self, *args: Any, **kwargs: Any) -> AnalysisJob:
        if any(
            kwargs.get(k) is not None
            for k in (
                "export",
                "spectrum",
                "spectrum_export",
                "dependency",
                "history",
                "axial",
                "material_static",
                "direct_history",
            )
        ):
            raise BackendError(
                "CLOUD_PLAN_UNSUPPORTED", "This task is unavailable in the bounded cloud profile"
            )
        job = super().submit(*args, **kwargs)
        # Same transaction as the job/reservation. A failure rolls everything back.
        self.session.execute(text("SELECT fea.cloud_admit(:job)"), {"job": job.job_id})
        return job


class CloudUnitOfWork(PostgresUnitOfWork):
    def __init__(self, engine: Any, scope: Any) -> None:
        super().__init__(engine, scope, allow_job_submission=False)

    def __enter__(self) -> Self:
        super().__enter__()
        self._active().execute(text("SET LOCAL fea.cloud_submission='native2d-free-v1'"))
        return self

    @property
    def jobs(self) -> CloudJobRepository:
        return CloudJobRepository(self._active(), self.scope)


class CloudQueue(PostgresWorkerQueue):
    def login_cleanup_candidates(self, principal: UUID) -> tuple[tuple[UUID, UUID], ...]:
        with self.transaction() as session:
            rows = session.execute(text("""
                SELECT r.project_id,r.id FROM fea.analysis_runs r
                LEFT JOIN fea.analysis_jobs j ON j.id=(r.job_ids->>-1)::uuid
                LEFT JOIN fea.job_attempts a ON a.id=j.active_attempt_id
                WHERE r.created_by=:owner AND r.error_code IS DISTINCT FROM :cleaned
                  AND (r.error_code=:pending OR j.state='failed'
                    OR (r.error_code='PLAN_EXPIRED'
                      AND jsonb_array_length(r.job_ids)<jsonb_array_length(r.request->'entries'))
                    OR (j.state IN ('running','cancel_requested')
                      AND a.lease_expires_at<=clock_timestamp())
                    OR (j.state IN ('queued','retry_wait')
                      AND j.available_at<=clock_timestamp()-interval '15 minutes'))
                ORDER BY r.created_at DESC,r.id LIMIT 5
            """), {"owner": principal, "pending": LOGIN_CLEANUP_PENDING, "cleaned": LOGIN_CLEANED})
            return tuple((row.project_id, row.id) for row in rows)

    def stop_login_run(
        self, principal: UUID, project: UUID, run: UUID, *, on_model_open: bool = False
    ) -> bool:
        with self.transaction() as session:
            entry = session.execute(text("""
                SELECT tenant_id,job_ids,error_code,paused,
                  jsonb_array_length(request->'entries') AS plan_count FROM fea.analysis_runs
                WHERE id=:run AND project_id=:project AND created_by=:owner FOR UPDATE
            """), {"run": run, "project": project, "owner": principal}).first()
            if not entry or entry.error_code == LOGIN_CLEANED:
                return False
            pending = entry.error_code == LOGIN_CLEANUP_PENDING or (
                entry.error_code == "PLAN_EXPIRED" and len(entry.job_ids) < entry.plan_count
            )
            if entry.job_ids:
                budgets = lock_budgets(session, entry.tenant_id, project)
                job = session.scalar(select(JobRow).where(
                    JobRow.id == UUID(entry.job_ids[-1]), JobRow.project_id == project,
                    JobRow.tenant_id == entry.tenant_id, JobRow.created_by == principal,
                ).with_for_update(key_share=True))
                if job is None:
                    return False
                now = server_now(session)
                if job.state in {"running", "cancel_requested"}:
                    attempt = session.scalar(select(AttemptRow).where(
                        AttemptRow.id == job.active_attempt_id,
                        AttemptRow.job_id == job.id, AttemptRow.fencing_token == job.fencing_token,
                    ).with_for_update(key_share=True))
                    if (
                        attempt is None
                        or attempt.state != "running"
                        or attempt.lease_expires_at > now
                    ):
                        return False
                    if job.state == "running":
                        job.state = "cancel_requested"
                        event(session, job, "CANCEL_REQUESTED", now, attempt.id)
                        session.flush()
                    self._settle(
                        session, job, attempt, budgets, now, LOGIN_CLEANUP_PENDING, expired=True
                    )
                elif job.state in {"queued", "retry_wait"}:
                    if job.available_at > now - timedelta(minutes=15):
                        # An explicitly paused run may be abandoned sooner if two bounded
                        # deliveries have already had time to be claimed.
                        if (
                            not on_model_open or not entry.paused
                            or job.available_at > now - timedelta(seconds=120)
                        ):
                            return False
                        if not session.scalar(text("""
                            SELECT EXISTS(SELECT 1 FROM fea.cloud_outbox
                              WHERE job_id=:job AND generation=:generation
                                AND send_count>=2 AND next_send_at<=:now)
                        """), {"job": job.id, "generation": job.attempt_count + 1, "now": now}):
                            return False
                    terminal(session, job, budgets, "cancelled", LOGIN_CLEANUP_PENDING, now)
                elif job.state != "failed" and not pending:
                    return False
            elif not pending:
                return False
            session.execute(text(
                "UPDATE fea.analysis_runs SET paused=true,error_code=:code WHERE id=:run"
            ), {"run": run, "code": LOGIN_CLEANUP_PENDING})
            return True

    def completed_run(self, job_id: UUID) -> tuple[UUID, Any, UUID] | None:
        from fea_backend.domain.security import AuthenticatedIdentity

        with self.transaction() as session:
            row = session.execute(text("""
                SELECT r.id,j.identity,j.project_id FROM fea.analysis_runs r
                JOIN fea.analysis_jobs j ON j.id=:job
                WHERE r.job_ids @> CAST(:ids AS jsonb) AND j.state='succeeded'
                  AND r.created_by=j.created_by AND r.tenant_id=j.tenant_id
                  AND r.project_id=j.project_id AND NOT r.paused
                  AND NOT EXISTS(SELECT 1 FROM fea.cloud_observations
                    WHERE singleton AND sandbox_hold_until>clock_timestamp())
                LIMIT 1
            """), {"job": job_id, "ids": json.dumps([str(job_id)])}).first()
            return (row[0], AuthenticatedIdentity.model_validate(row[1]), row[2]) if row else None

    def recover_run_tail(self, anchor: UUID) -> None:
        """A redelivered anchor may have already handed off to a later task."""
        with self.transaction() as session:
            tail = session.execute(text("""
                SELECT j.id,j.state,j.available_at>clock_timestamp() AS waiting,
                  EXISTS(SELECT 1 FROM fea.cloud_observations o
                    WHERE o.singleton AND o.sandbox_hold_until>clock_timestamp()) AS held
                FROM fea.analysis_runs r
                JOIN fea.analysis_jobs a ON a.id=:anchor AND a.state='succeeded'
                JOIN fea.analysis_jobs j ON j.id=(r.job_ids->>-1)::uuid AND j.id<>a.id
                WHERE r.job_ids @> CAST(:ids AS jsonb) AND NOT r.paused
                  AND (a.project_id,a.tenant_id,a.created_by) =
                    (r.project_id,r.tenant_id,r.created_by)
                  AND (j.project_id,j.tenant_id,j.created_by) =
                    (r.project_id,r.tenant_id,r.created_by)
            """), {"anchor": anchor, "ids": json.dumps([str(anchor)])}).first()
        if tail is None or tail.state in {"failed", "cancelled"}:
            return
        if tail.held:
            raise BackendError("CLOUD_HANDOFF_HELD", "Sandbox cleanup or expiry is pending")
        if tail.state in {"running", "cancel_requested"}:
            self.reap(limit=1, job_ids=(tail.id,))
            # Reread after the normal retry window, which also covers a reaped attempt's backoff.
            raise BackendError("CLOUD_BUSY", "Run tail is being recovered")
        if tail.state == "retry_wait" and tail.waiting:
            raise BackendError("CLOUD_BUSY", "Run tail is waiting for its retry window")

    def pause_run(self, run: UUID, code: str) -> None:
        with self.transaction() as session:
            session.execute(text(
                "UPDATE fea.analysis_runs SET paused=true,error_code=:code WHERE id=:id "
                "AND error_code IS DISTINCT FROM :pending AND error_code IS DISTINCT FROM :cleaned"
            ), {
                "id": run, "code": code, "pending": LOGIN_CLEANUP_PENDING, "cleaned": LOGIN_CLEANED,
            })

    def reserve_runtime_sandbox(self, attempt_id: UUID, snapshot_id: str) -> None:
        from fea_backend.workers.cloud.artifact import runtime_wheel

        _, fingerprint = runtime_wheel(snapshot_id)
        with self.transaction() as session:
            session.execute(
                text("SELECT fea.free_cloud_reserve_runtime_attempt(:attempt,:snapshot,:runtime)"),
                {"attempt": attempt_id, "snapshot": snapshot_id, "runtime": fingerprint},
            )

    def reserve_sandbox(self, attempt_id: UUID, snapshot_id: str) -> None:
        with self.transaction() as session:
            session.execute(
                text("SELECT fea.free_cloud_reserve_attempt(:attempt,:snapshot)"),
                {"attempt": attempt_id, "snapshot": snapshot_id},
            )

    def admit_consumer(self, job: UUID, generation: int, snapshot: str) -> bool:
        with self.transaction() as session:
            return (
                session.scalar(
                    text("SELECT fea.free_cloud_consume(:job,:generation,:snapshot)"),
                    {"job": job, "generation": generation, "snapshot": snapshot},
                )
                is True
            )

    def fail_waiting(self, job_id: UUID, code: str) -> None:
        with self.transaction() as session:
            job = session.scalar(select(JobRow).where(JobRow.id == job_id))
            if job is None:
                return
            admitted = session.scalar(
                text(
                    "SELECT EXISTS(SELECT 1 FROM fea.cloud_outbox "
                    "WHERE job_id=:id AND generation=1)"
                ),
                {"id": job_id},
            )
            if not admitted:
                return
            budgets = lock_budgets(session, job.tenant_id, job.project_id)
            session.refresh(job, with_for_update=True)
            if job.state in {"queued", "retry_wait"}:
                terminal(session, job, budgets, "failed", code, server_now(session))

    def recover_model_pdelta(self, principal: UUID, project: UUID, ids: tuple[UUID, ...]) -> None:
        if not ids:
            return
        with self.transaction() as session:
            rows = tuple(session.execute(text("""
                SELECT j.id,j.tenant_id,j.state
                FROM fea.analysis_jobs j
                LEFT JOIN fea.job_attempts a ON a.id=j.active_attempt_id
                WHERE j.id=ANY(:ids) AND j.created_by=:owner AND j.project_id=:project AND j.kind='p_delta'
                  AND EXISTS(SELECT FROM fea.cloud_outbox o WHERE o.job_id=j.id AND o.generation=1)
                  AND ((j.state IN ('queued','retry_wait') AND
                        j.available_at<=clock_timestamp()-interval '15 minutes')
                    OR (j.state IN ('running','cancel_requested') AND a.lease_expires_at<=clock_timestamp()))
                ORDER BY j.created_at LIMIT 5
            """), {"owner": principal, "project": project, "ids": list(ids)}))
        running = tuple(row.id for row in rows if row.state in {"running", "cancel_requested"})
        if running:
            self.reap(limit=5, job_ids=running)
        for row in rows:
            if row.state not in {"queued", "retry_wait"}:
                continue
            with self.transaction() as session:
                budgets = lock_budgets(session, row.tenant_id, project)
                job = session.get(JobRow, row.id, with_for_update=True)
                now = server_now(session)
                if job and job.state in {"queued", "retry_wait"} and job.available_at <= now - timedelta(minutes=15):
                    terminal(session, job, budgets, "cancelled", LOGIN_CLEANUP_PENDING, now)

    def recover(self) -> tuple[UUID, ...]:
        with self.transaction() as session:
            ids = tuple(
                session.scalars(
                    text("""
                SELECT j.id FROM fea.analysis_jobs j
                WHERE j.state IN ('running','cancel_requested')
                  AND EXISTS(SELECT 1 FROM fea.cloud_outbox o
                             WHERE o.job_id=j.id AND o.generation=1)
                ORDER BY j.created_at LIMIT 10
            """)
                )
            )
        return self.reap(limit=10, job_ids=ids)

    def claim_notified(
        self, worker_id: UUID, check: ExecutionCheck, job_id: UUID, generation: int
    ) -> JobLease | None:
        def gate(session: Session) -> None:
            # This lock gates cloud Sandbox starts only. No trigger or global change
            # is attached to ordinary jobs, claims, heartbeat, cancellation or reaping.
            if session.scalar(text("SELECT pg_try_advisory_xact_lock(761904138220)")) is not True:
                raise CloudClaimContention()
            exists = session.scalar(
                text(
                    "SELECT EXISTS(SELECT 1 FROM fea.cloud_outbox "
                    "WHERE job_id=:job AND generation=:generation)"
                ),
                {"job": job_id, "generation": generation},
            )
            if not exists:
                raise BackendError("CLOUD_NOTIFICATION_STALE", "Notification is not admitted")
            held = session.scalar(
                text(
                    "SELECT sandbox_hold_until>clock_timestamp() FROM fea.cloud_observations "
                    "WHERE singleton"
                )
            )
            if held:
                raise CloudSandboxHeld()
            active = session.scalar(
                text("""
                SELECT EXISTS(SELECT 1 FROM fea.analysis_jobs j
                WHERE j.id<>:job AND j.state IN ('running','cancel_requested')
                  AND EXISTS(SELECT 1 FROM fea.cloud_outbox o
                             WHERE o.job_id=j.id AND o.generation=1))
            """),
                {"job": job_id},
            )
            if active:
                raise BackendError("CLOUD_BUSY", "One cloud attempt is already active")

        def reserve(session: Session, lease: JobLease) -> None:
            # If the function dies, wait beyond the bounded create operation (90s)
            # plus independent VM lifetime (75s). A new DB lease cannot overlap
            # a potentially orphaned VM. Confirmed destruction releases this early.
            session.execute(
                text(
                    "UPDATE fea.cloud_observations SET sandbox_attempt=:attempt,"
                    "sandbox_hold_until=clock_timestamp()+interval '180 seconds' WHERE singleton"
                ),
                {"attempt": lease.token.attempt_id},
            )

        return self.claim(
            worker_id,
            check,
            job_id=job_id,
            generation=generation,
            before_claim=gate,
            after_claim=reserve,
        )

    def release_sandbox(self, lease: JobLease) -> None:
        with self.transaction() as session:
            session.execute(
                text(
                    "UPDATE fea.cloud_observations SET "
                    "sandbox_attempt=NULL,sandbox_hold_until=NULL "
                    "WHERE singleton AND sandbox_attempt=:attempt"
                ),
                {"attempt": lease.token.attempt_id},
            )

    def retry_needed(self, job_id: UUID, generation: int) -> bool:
        with self.transaction() as session:
            job = session.scalar(select(JobRow).where(JobRow.id == job_id))
            return (
                job is not None
                and job.state in {"queued", "retry_wait"}
                and job.attempt_count + 1 == generation
            )

    def due(self, *, limit: int = 10) -> list[tuple[UUID, int, int]]:
        if not 1 <= limit <= 10:
            raise ValueError("Cloud dispatch batch is bounded to 10")
        with self.transaction() as session:
            # Recover only jobs explicitly admitted by CloudUnitOfWork. A recovered
            # lease receives a NEW generation; duplicate deliveries keep the old one.
            session.execute(
                text("""
                INSERT INTO fea.cloud_outbox(job_id,generation,next_send_at)
                SELECT j.id,j.attempt_count+1,j.available_at FROM fea.analysis_jobs j
                WHERE j.state IN ('queued','retry_wait') AND j.attempt_count<j.max_attempts
                  AND EXISTS(SELECT 1 FROM fea.cloud_outbox o
                             WHERE o.job_id=j.id AND o.generation=1)
                ON CONFLICT DO NOTHING
            """)
            )
            rows = session.execute(
                text("""
                WITH candidates AS (
                    SELECT o.job_id,o.generation FROM fea.cloud_outbox o
                    JOIN fea.analysis_jobs j ON j.id=o.job_id
                    WHERE o.next_send_at<=clock_timestamp() AND o.send_count<8
                      AND j.state IN ('queued','retry_wait')
                      AND o.generation=j.attempt_count+1
                      AND j.available_at<=clock_timestamp()
                    ORDER BY o.next_send_at,o.job_id LIMIT :limit
                    FOR UPDATE OF o SKIP LOCKED
                )
                UPDATE fea.cloud_outbox o SET send_count=o.send_count+1,
                    next_send_at=clock_timestamp()+interval '60 seconds'
                FROM candidates c WHERE o.job_id=c.job_id AND o.generation=c.generation
                RETURNING o.job_id,o.generation,o.send_count
            """),
                {"limit": limit},
            ).all()
            return [(row[0], row[1], row[2]) for row in rows]

    def expire_undelivered(self) -> int:
        # Fixed batch and age. All refunds/events use the existing budget ledger.
        with self.transaction() as session:
            ids = list(
                session.scalars(
                    text("""
                SELECT j.id FROM fea.analysis_jobs j
                WHERE j.state IN ('queued','retry_wait')
                  AND EXISTS(SELECT 1 FROM fea.cloud_outbox o
                             WHERE o.job_id=j.id AND o.generation=1
                               AND o.created_at<clock_timestamp()-interval '15 minutes')
                ORDER BY j.created_at LIMIT 10
            """)
                )
            )
        expired = 0
        for job_id in ids:
            with self.transaction() as session:
                job = session.scalar(select(JobRow).where(JobRow.id == job_id))
                if job is None:
                    continue
                budgets = lock_budgets(session, job.tenant_id, job.project_id)
                session.refresh(job, with_for_update=True)
                now = server_now(session)
                if job.state not in {"queued", "retry_wait"}:
                    continue
                terminal(session, job, budgets, "failed", "CLOUD_DELIVERY_EXHAUSTED", now)
                expired += 1
        return expired
