from fea_backend.domain.material_static_diagnostics import (
    MaterialStaticFailureReport,
    MaterialStaticJobDiagnostic,
)
from fea_backend.domain.axial_diagnostics import AxialFailureReport, AxialJobDiagnostic

"""Controlled worker-role queue commands. PostgreSQL owns clocks, locks, leases and fairness."""

import re
from fea_backend.domain.pdelta_diagnostics import PDeltaFailureReport, PDeltaJobDiagnostic
from fea_backend.domain.direct_diagnostics import DirectFailureReport, DirectJobDiagnostic
from fea_backend.domain.direct_history_task import FrozenDirectTask
from fea_backend.domain.serialization import contract_hash
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import Engine, case, exists, or_, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, aliased
from sqlalchemy.sql import ColumnElement

from fea_backend.application.analysis_plans.planner import plan_hash
from fea_backend.application.jobs.ports import ExecutionCheck
from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.jobs import (
    RETRYABLE,
    AnalysisJob,
    ExecutionAuthorization,
    JobLease,
    LeaseToken,
    Phase,
    QueuePolicy,
)
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.spectrum_task import FrozenSpectrumTask
from fea_backend.domain.spectrum_waiting import FrozenSpectrumDependency
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import database_error, ensure_runtime_role
from fea_backend.infrastructure.db.jobs import (
    Budget,
    charge,
    event,
    job_view,
    lock_budgets,
    server_now,
    terminal,
)
from fea_backend.infrastructure.db.mappings import (
    AttemptRow,
    JobRow,
    PlanRow,
    ProjectBudgetRow,
    TenantBudgetRow,
)

AUTH_DENIAL = frozenset(
    {"AUTH_INVALID", "ACTION_FORBIDDEN", "RESOURCE_NOT_FOUND", "PROJECT_ACCESS_DENIED"}
)


class PostgresWorkerQueue:
    def __init__(self, engine: Engine, policy: QueuePolicy | None = None) -> None:
        self.engine = engine
        self.policy = policy if policy is not None else QueuePolicy()

    @contextmanager
    def transaction(self) -> Iterator[Session]:
        """Internal publisher integration point; M14 must check live() in this same transaction."""
        try:
            with Session(self.engine, expire_on_commit=False, autoflush=False) as session:
                with session.begin():
                    ensure_runtime_role(session, allow_queue_worker=True)
                    if session.scalar(text("SELECT fea.is_queue_worker()")) is not True:
                        raise BackendError(
                            "QUEUE_WORKER_ROLE_REQUIRED", "Dedicated queue role required"
                        )
                    session.execute(text("SET LOCAL statement_timeout='15000'"))
                    session.execute(text("SET LOCAL lock_timeout='5000'"))
                    session.execute(text("SET LOCAL idle_in_transaction_session_timeout='30000'"))
                    yield session
                    session.flush()
        except DBAPIError as exc:
            raise database_error(exc) from None

    @staticmethod
    def _plan(session: Session, job: JobRow) -> AnalysisPlan:
        row = session.scalar(
            select(PlanRow).where(
                PlanRow.id == job.plan_id,
                PlanRow.tenant_id == job.tenant_id,
                PlanRow.project_id == job.project_id,
            )
        )
        if row is None:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen plan is unavailable")
        plan = AnalysisPlan.model_validate(row.payload)
        if (
            plan.plan_hash != job.plan_hash
            or plan_hash(plan) != job.plan_hash
            or plan.execution is None
            or plan.execution.test_only
        ):
            raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen execution differs")
        return plan

    @staticmethod
    def _authorization(job: JobRow, plan: AnalysisPlan) -> ExecutionAuthorization:
        identity = AuthenticatedIdentity.model_validate(job.identity)
        if identity.principal_id != job.created_by:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Captured job identity differs")
        return ExecutionAuthorization(
            identity=identity,
            project_id=job.project_id,
            revision_id=job.revision_id,
            revision_hash=plan.revision_hash,
            source_result_id=job.task_payload.get("source_result_id") if job.task_payload else None,
        )

    def _lease(self, session: Session, job: JobRow, attempt: AttemptRow) -> JobLease:
        return JobLease(
            token=LeaseToken(
                tenant_id=job.tenant_id,
                project_id=job.project_id,
                job_id=job.id,
                attempt_id=attempt.id,
                worker_id=attempt.worker_id,
                fencing_token=job.fencing_token,
            ),
            job=job_view(job),
            plan=self._plan(session, job),
            lease_expires_at=attempt.lease_expires_at,
            deadline_at=attempt.deadline_at,
            task_payload=job.task_payload,
            dependency_payload=job.dependency_payload,
        )

    def claim(
        self,
        worker_id: UUID,
        check: ExecutionCheck,
        *,
        job_id: UUID | None = None,
        generation: int | None = None,
        before_claim: Callable[[Session], None] | None = None,
        after_claim: Callable[[Session, JobLease], None] | None = None,
    ) -> JobLease | None:
        if (job_id is None) != (generation is None) or (
            generation is not None and not 1 <= generation <= 3
        ):
            raise ValueError("A cloud notification requires both job ID and generation 1..3")
        with self.transaction() as session:
            if before_claim is not None:
                before_claim(session)
            now = server_now(session)
            parent = aliased(JobRow)
            dependency_ready = or_(
                JobRow.dependency_payload.is_(None),
                exists(
                    select(parent.id).where(
                        parent.id == JobRow.source_job_id,
                        parent.state.in_(("succeeded", "failed", "cancelled")),
                    )
                ),
            )
            ready: tuple[ColumnElement[bool], ...] = (
                JobRow.state.in_(("queued", "retry_wait")),
                JobRow.available_at <= now,
                dependency_ready,
            )
            if job_id is not None:
                # Every fairness/resource subquery sees the same bounded candidate.
                # Duplicate messages for a running or older generation cannot claim again.
                ready += (JobRow.id == job_id, JobRow.attempt_count + 1 == generation)
            # Pick a fitting tenant, then a fitting project, by persisted last service time.
            # Lock one budget row, not the entire candidate set, so other workers can advance.
            fits = (
                select(JobRow.id)
                .join(
                    ProjectBudgetRow,
                    (ProjectBudgetRow.tenant_id == JobRow.tenant_id)
                    & (ProjectBudgetRow.project_id == JobRow.project_id),
                )
                .where(
                    *ready,
                    JobRow.tenant_id == TenantBudgetRow.tenant_id,
                    JobRow.memory_mib + TenantBudgetRow.active_memory_mib
                    <= TenantBudgetRow.memory_limit_mib,
                    ProjectBudgetRow.active_count < ProjectBudgetRow.concurrency_limit,
                    JobRow.memory_mib + ProjectBudgetRow.active_memory_mib
                    <= ProjectBudgetRow.memory_limit_mib,
                )
                .correlate(TenantBudgetRow)
            )
            tenant = session.scalar(
                select(TenantBudgetRow)
                .where(
                    TenantBudgetRow.active_count < TenantBudgetRow.concurrency_limit, exists(fits)
                )
                .order_by(
                    TenantBudgetRow.last_claimed_at.asc().nulls_first(), TenantBudgetRow.tenant_id
                )
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if tenant is None:
                return None
            project_fits = (
                select(JobRow.id)
                .where(
                    *ready,
                    JobRow.tenant_id == ProjectBudgetRow.tenant_id,
                    JobRow.project_id == ProjectBudgetRow.project_id,
                    JobRow.memory_mib + tenant.active_memory_mib <= tenant.memory_limit_mib,
                    JobRow.memory_mib + ProjectBudgetRow.active_memory_mib
                    <= ProjectBudgetRow.memory_limit_mib,
                )
                .correlate(ProjectBudgetRow)
            )
            project = session.scalar(
                select(ProjectBudgetRow)
                .where(
                    ProjectBudgetRow.tenant_id == tenant.tenant_id,
                    ProjectBudgetRow.active_count < ProjectBudgetRow.concurrency_limit,
                    exists(project_fits),
                )
                .order_by(
                    ProjectBudgetRow.last_claimed_at.asc().nulls_first(),
                    ProjectBudgetRow.project_id,
                )
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if project is None:
                return None
            aged = now - timedelta(seconds=self.policy.aging_seconds)
            job = session.scalar(
                select(JobRow)
                .where(
                    *ready,
                    JobRow.tenant_id == tenant.tenant_id,
                    JobRow.project_id == project.project_id,
                    JobRow.memory_mib + tenant.active_memory_mib <= tenant.memory_limit_mib,
                    JobRow.memory_mib + project.active_memory_mib <= project.memory_limit_mib,
                )
                .order_by(
                    case((JobRow.created_at <= aged, JobRow.created_at), else_=now),
                    case((JobRow.resource_class == "interactive", 0), else_=1),
                    JobRow.wall_ms,
                    JobRow.created_at,
                    JobRow.id,
                )
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if job is None:
                return None
            tenant.last_claimed_at = project.last_claimed_at = now
            plan = self._plan(session, job)
            try:
                check(self._authorization(job, plan))
            except BackendError as exc:
                if exc.code not in AUTH_DENIAL:
                    raise
                terminal(session, job, (tenant, project), "cancelled", "AUTHORIZATION_REVOKED", now)
                session.flush()
                return None
            if job.state == "retry_wait":
                job.state = "queued"
                event(session, job, "RETRY_READY", now)
                session.flush()
            ordinal = job.attempt_count + 1
            if ordinal > job.max_attempts or job.reserved_ms < job.wall_ms:
                terminal(session, job, (tenant, project), "failed", "RETRY_BUDGET_EXHAUSTED", now)
                session.flush()
                return None
            now = server_now(session)
            tenant.last_claimed_at = project.last_claimed_at = now
            deadline = now + timedelta(milliseconds=job.wall_ms)
            attempt = AttemptRow(
                id=uuid4(),
                tenant_id=job.tenant_id,
                project_id=job.project_id,
                job_id=job.id,
                ordinal=ordinal,
                fencing_token=ordinal,
                worker_id=worker_id,
                state="running",
                started_at=now,
                heartbeat_at=now,
                deadline_at=deadline,
                lease_expires_at=min(deadline, now + timedelta(seconds=self.policy.lease_seconds)),
                charged_ms=0,
            )
            session.add(attempt)
            session.flush()
            job.attempt_count = job.fencing_token = ordinal
            job.state, job.phase, job.active_attempt_id, job.error_code = (
                "running",
                "loading",
                attempt.id,
                None,
            )
            for budget in (tenant, project):
                budget.active_count += 1
                budget.active_memory_mib += job.memory_mib
            event(session, job, "CLAIMED", now, attempt.id)
            session.flush()
            lease = self._lease(session, job, attempt)
            if after_claim is not None:
                after_claim(session, lease)
            return lease

    def live(
        self, session: Session, token: LeaseToken, *, allow_expired: bool = False
    ) -> tuple[JobRow, AttemptRow, tuple[Budget, Budget], datetime]:
        """Ownership fence. Caller must finish publication in this SAME transaction."""
        budgets = lock_budgets(session, token.tenant_id, token.project_id)
        # Immutable job/attempt keys never change. NO KEY UPDATE still serializes
        # owners/reapers but permits FK KEY SHARE during artifact reservation.
        # FOR UPDATE here deadlocks with the artifact's attempt -> job FK checks.
        job = session.scalar(
            select(JobRow)
            .where(
                JobRow.id == token.job_id,
                JobRow.tenant_id == token.tenant_id,
                JobRow.project_id == token.project_id,
            )
            .with_for_update(key_share=True)
        )
        attempt = session.scalar(
            select(AttemptRow)
            .where(
                AttemptRow.id == token.attempt_id,
                AttemptRow.job_id == token.job_id,
                AttemptRow.tenant_id == token.tenant_id,
                AttemptRow.project_id == token.project_id,
            )
            .with_for_update(key_share=True)
        )
        now = server_now(session)
        if (
            job is None
            or attempt is None
            or job.active_attempt_id != token.attempt_id
            or job.fencing_token != token.fencing_token
            or attempt.fencing_token != token.fencing_token
            or attempt.worker_id != token.worker_id
            or attempt.state != "running"
            or job.state not in {"running", "cancel_requested"}
            or not allow_expired
            and attempt.lease_expires_at <= now
        ):
            raise BackendError(
                "JOB_OWNERSHIP_LOST", "Attempt lease/fencing ownership is no longer valid"
            )
        return job, attempt, budgets, now

    def bind_spectrum(self, token: LeaseToken, task: FrozenSpectrumTask) -> JobLease:
        with self.transaction() as session:
            job, attempt, _, _ = self.live(session, token)
            if job.state == "cancel_requested":
                raise BackendError("CANCELLED", "Dependency cancellation committed")
            if job.kind != "response_spectrum" or job.dependency_payload is None:
                raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "No deferred dependency")
            pending = FrozenSpectrumDependency.model_validate(job.dependency_payload)
            if (
                task.query != pending.query
                or task.wall_time_seconds != pending.wall_time_seconds
                or task.memory_mib != pending.memory_mib
            ):
                raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Resolution differs from request")
            if job.task_payload is not None:
                if job.task_payload != task.model_dump(mode="json"):
                    raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Dependency already bound")
            else:
                job.task_payload = task.model_dump(mode="json")
                job.source_result_id = task.source_result_id
                event(session, job, "DEPENDENCY_BOUND", server_now(session), attempt.id)
                session.flush()
            return self._lease(session, job, attempt)

    def execution_authorization(self, token: LeaseToken) -> ExecutionAuthorization:
        with self.transaction() as session:
            job, _, _, _ = self.live(session, token)
            return self._authorization(job, self._plan(session, job))

    def heartbeat(
        self, token: LeaseToken, check: ExecutionCheck, phase: Phase | None = None
    ) -> JobLease:
        if phase is not None and phase not in {
            "loading",
            "validating",
            "meshing",
            "assembling",
            "solving",
            "postprocessing",
            "publishing",
        }:
            raise BackendError("JOB_PHASE_INVALID", "Unknown worker phase")
        with self.transaction() as session:
            job, attempt, _, now = self.live(session, token)
            try:
                check(self._authorization(job, self._plan(session, job)))
            except BackendError as exc:
                if exc.code not in AUTH_DENIAL:
                    raise
                if job.state == "running":
                    job.state = "cancel_requested"
                    event(session, job, "AUTHORIZATION_REVOKED", now, attempt.id)
            now = server_now(session)
            if attempt.lease_expires_at <= now:
                raise BackendError(
                    "JOB_OWNERSHIP_LOST", "Lease expired during authorization recheck"
                )
            if job.state == "running" and phase is not None and phase != job.phase:
                job.phase = phase
                event(session, job, "PHASE_CHANGED", now, attempt.id)
            attempt.heartbeat_at = now
            attempt.lease_expires_at = min(
                attempt.deadline_at, now + timedelta(seconds=self.policy.lease_seconds)
            )
            session.flush()
            return self._lease(session, job, attempt)

    def _settle(
        self,
        session: Session,
        job: JobRow,
        attempt: AttemptRow,
        budgets: tuple[Budget, Budget],
        now: datetime,
        code: str,
        *,
        expired: bool = False,
    ) -> AnalysisJob:
        cancelled = job.state == "cancel_requested"
        charge(session, job, attempt, budgets, now, expired=expired)
        attempt.state = "cancelled" if cancelled else ("expired" if expired else "failed")
        attempt.finished_at, attempt.error_code = now, code
        if cancelled:
            terminal(session, job, budgets, "cancelled", "CANCELLED", now, attempt.id)
        elif (
            code in RETRYABLE
            and job.attempt_count < job.max_attempts
            and job.reserved_ms >= job.wall_ms
        ):
            job.state, job.active_attempt_id, job.error_code = "retry_wait", None, code
            job.available_at = now + timedelta(seconds=min(60, 2**job.attempt_count))
            event(session, job, "RETRY_SCHEDULED", now, attempt.id)
        else:
            terminal(session, job, budgets, "failed", code, now, attempt.id)
        session.flush()
        return job_view(job)

    def fail(
        self,
        token: LeaseToken,
        code: str,
        *,
        diagnostic: DirectFailureReport
        | PDeltaFailureReport
        | AxialFailureReport
        | MaterialStaticFailureReport
        | None = None,
    ) -> AnalysisJob:
        if re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", code) is None:
            raise BackendError("ERROR_CODE_INVALID", "Stable failure code required")
        with self.transaction() as session:
            job, attempt, budgets, now = self.live(session, token)
            if isinstance(diagnostic, MaterialStaticFailureReport):
                from fea_backend.domain.material_static_task import FrozenMaterialStaticTask

                diagnostic = MaterialStaticFailureReport.model_validate(
                    diagnostic.model_dump(mode="json")
                )
                if job.kind != "material_static" or not diagnostic.matches(
                    FrozenMaterialStaticTask.model_validate(job.task_payload), code
                ):
                    raise BackendError(
                        "MATERIAL_STATIC_DIAGNOSTIC_INVALID",
                        "Failure trace differs from frozen task",
                    )
            elif isinstance(diagnostic, AxialFailureReport):
                from fea_backend.domain.unilateral_task import FrozenAxialTask

                diagnostic = AxialFailureReport.model_validate(diagnostic.model_dump(mode="json"))
                if job.kind != "unilateral_axial" or not diagnostic.matches(
                    FrozenAxialTask.model_validate(job.task_payload), code
                ):
                    raise BackendError(
                        "UNILATERAL_DIAGNOSTIC_INVALID", "Failure trace differs from frozen task"
                    )
            elif isinstance(diagnostic, PDeltaFailureReport):
                from fea_backend.domain.pdelta_task import FrozenPDeltaTask

                diagnostic = PDeltaFailureReport.model_validate(diagnostic.model_dump(mode="json"))
                if job.kind != "p_delta" or not diagnostic.matches(
                    FrozenPDeltaTask.model_validate(job.task_payload), code
                ):
                    raise BackendError(
                        "PDELTA_DIAGNOSTIC_INVALID", "Failure trace differs from frozen task"
                    )
            elif diagnostic is not None:
                diagnostic = DirectFailureReport.model_validate(diagnostic.model_dump(mode="json"))
                if job.kind != "direct_history":
                    raise BackendError(
                        "DIRECT_DIAGNOSTIC_INVALID", "Failure trace requires a direct job"
                    )
                task = FrozenDirectTask.model_validate(job.task_payload)
                grid = task.definition.settings.grid
                if (
                    diagnostic.task_hash != contract_hash(task)
                    or diagnostic.revision_id != task.revision_id
                    or diagnostic.compiled_hash != task.compiled_hash
                    or diagnostic.runtime_source_hash != task.runtime_source_hash
                    or diagnostic.diagnostic.error_code != code
                    or diagnostic.diagnostic.failed_step > grid.steps
                    or diagnostic.diagnostic.failed_time
                    != diagnostic.diagnostic.failed_step * grid.dt
                    or len(diagnostic.diagnostic.iterations)
                    > task.definition.settings.newton.max_iterations
                ):
                    raise BackendError(
                        "DIRECT_DIAGNOSTIC_INVALID", "Failure trace differs from frozen task"
                    )
            if diagnostic is not None and job.state == "running" and job.max_attempts == 1:
                wrapper = (
                    MaterialStaticJobDiagnostic
                    if isinstance(diagnostic, MaterialStaticFailureReport)
                    else (
                        AxialJobDiagnostic
                        if isinstance(diagnostic, AxialFailureReport)
                        else (
                            PDeltaJobDiagnostic
                            if isinstance(diagnostic, PDeltaFailureReport)
                            else DirectJobDiagnostic
                        )
                    )
                )
                job.task_diagnostic = wrapper(attempt_id=attempt.id, report=diagnostic).model_dump(
                    mode="json"
                )
            return self._settle(session, job, attempt, budgets, now, code)

    def acknowledge_cancel(self, token: LeaseToken) -> AnalysisJob:
        with self.transaction() as session:
            job, attempt, budgets, now = self.live(session, token)
            if job.state != "cancel_requested":
                raise BackendError("CANCEL_NOT_REQUESTED", "Cancellation has not been requested")
            return self._settle(session, job, attempt, budgets, now, "CANCELLED")

    def reap(
        self, limit: int = 100, *, job_ids: tuple[UUID, ...] | None = None
    ) -> tuple[UUID, ...]:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise BackendError("PAGINATION_INVALID", "Invalid lease recovery batch")
        with self.transaction() as session:
            selected = () if job_ids is None else (AttemptRow.job_id.in_(job_ids),)
            rows = session.scalars(
                select(AttemptRow)
                .where(
                    AttemptRow.state == "running",
                    AttemptRow.lease_expires_at <= server_now(session),
                    *selected,
                )
                .order_by(AttemptRow.lease_expires_at, AttemptRow.id)
                .limit(limit)
            )
            tokens = tuple(
                LeaseToken(
                    tenant_id=r.tenant_id,
                    project_id=r.project_id,
                    job_id=r.job_id,
                    attempt_id=r.id,
                    worker_id=r.worker_id,
                    fencing_token=r.fencing_token,
                )
                for r in rows
            )
        recovered = []
        for token in tokens:
            with self.transaction() as session:
                try:
                    job, attempt, budgets, now = self.live(session, token, allow_expired=True)
                except BackendError as exc:
                    if exc.code == "JOB_OWNERSHIP_LOST":
                        continue
                    raise
                if attempt.lease_expires_at > now:
                    continue  # A concurrent heartbeat won before the locked recheck.
                code = "WALL_TIME_LIMIT" if attempt.deadline_at <= now else "WORKER_LOST"
                self._settle(session, job, attempt, budgets, now, code, expired=True)
                recovered.append(job.id)
        return tuple(recovered)
