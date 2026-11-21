"""Scoped job repositories and shared transactional budget/ownership primitives."""

from fea_backend.domain.direct_diagnostics import DirectJobDiagnostic
from fea_backend.domain.material_static_diagnostics import MaterialStaticJobDiagnostic
from fea_backend.domain.axial_diagnostics import AxialJobDiagnostic
from fea_backend.domain.pdelta_diagnostics import PDeltaJobDiagnostic
from fea_backend.domain.direct_history_task import FrozenDirectTask, DirectStatus, DirectTaskOutput

import math
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from fea_backend.application.analysis_plans.planner import plan_hash
from fea_backend.application.cursors import decode_cursor, encode_cursor
from fea_backend.domain.contracts import AnalysisPlan, ProjectScope
from fea_backend.domain.exports import (
    EXPORT_MEMORY_MIB,
    EXPORT_WALL_MS,
    ExportOutput,
    ExportStatus,
    FrozenExport,
)
from fea_backend.domain.jobs import (
    AnalysisJob,
    BudgetSnapshot,
    JobEvent,
    JobOptions,
    QueuePolicy,
)
from fea_backend.domain.queries import PLAN_VALIDITY_SECONDS, FrozenPlan, JobPage
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.history_task import FrozenHistoryTask, HistoryStatus, HistoryTaskOutput
from fea_backend.domain.pdelta_task import FrozenPDeltaTask, PDeltaStatus, PDeltaTaskOutput
from fea_backend.domain.material_static_task import FrozenMaterialStaticTask, MaterialStaticStatus, MaterialStaticTaskOutput
from fea_backend.domain.unilateral_task import FrozenAxialTask, AxialStatus, AxialTaskOutput
from fea_backend.domain.spectrum_exports import (
    FrozenSpectrumExport,
    SpectrumExportOutput,
    SpectrumExportStatus,
)
from fea_backend.domain.spectrum_output import SpectrumTaskOutput
from fea_backend.domain.spectrum_queries import SpectrumStatus
from fea_backend.domain.spectrum_task import FrozenSpectrumTask
from fea_backend.domain.spectrum_waiting import FrozenSpectrumDependency, SpectrumWaitingStatus
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import (
    AttemptRow,
    EventRow,
    JobRow,
    LedgerRow,
    PlanRow,
    ProjectBudgetRow,
    TenantBudgetRow,
)
from fea_backend.infrastructure.db.repositories import ScopedRepository

Budget = TenantBudgetRow | ProjectBudgetRow


def job_view(row: JobRow) -> AnalysisJob:
    return AnalysisJob.model_validate(
        {
            name: getattr(row, "id" if name == "job_id" else name)
            for name in AnalysisJob.model_fields
            if name != "progress"
        }
    )


def server_now(session: Session) -> datetime:
    value = session.scalar(select(func.clock_timestamp()))
    assert isinstance(value, datetime)
    return value


def lock_budgets(session: Session, tenant: UUID, project: UUID) -> tuple[Budget, Budget]:
    first = session.scalar(
        select(TenantBudgetRow).where(TenantBudgetRow.tenant_id == tenant).with_for_update()
    )
    second = session.scalar(
        select(ProjectBudgetRow)
        .where(ProjectBudgetRow.tenant_id == tenant, ProjectBudgetRow.project_id == project)
        .with_for_update()
    )
    if first is None or second is None:
        raise BackendError("QUEUE_BUDGET_UNAVAILABLE", "Queue budget is unavailable")
    return first, second


def event(
    session: Session, job: JobRow, code: str, now: datetime, attempt_id: UUID | None = None
) -> None:
    job.event_sequence += 1
    session.add(
        EventRow(
            tenant_id=job.tenant_id,
            project_id=job.project_id,
            job_id=job.id,
            sequence=job.event_sequence,
            attempt_id=attempt_id,
            state=job.state,
            phase=job.phase,
            code=code,
            created_at=now,
        )
    )


def ledger(
    session: Session,
    job: JobRow,
    code: str,
    reserved: int,
    spent: int,
    now: datetime,
    attempt_id: UUID | None = None,
) -> None:
    session.add(
        LedgerRow(
            id=uuid4(),
            tenant_id=job.tenant_id,
            project_id=job.project_id,
            job_id=job.id,
            attempt_id=attempt_id,
            code=code,
            reserved_delta_ms=reserved,
            spent_delta_ms=spent,
            created_at=now,
        )
    )


def terminal(
    session: Session,
    job: JobRow,
    budgets: tuple[Budget, Budget],
    state: str,
    code: str,
    now: datetime,
    attempt_id: UUID | None = None,
) -> None:
    refund = job.reserved_ms
    for budget in budgets:
        budget.reserved_ms -= refund
        budget.open_count -= 1
    job.reserved_ms = 0
    job.state, job.finished_at, job.active_attempt_id, job.error_code = state, now, None, code
    if refund:
        ledger(session, job, "REFUND", -refund, 0, now, attempt_id)
    event(session, job, code, now, attempt_id)


def charge(
    session: Session,
    job: JobRow,
    attempt: AttemptRow,
    budgets: tuple[Budget, Budget],
    now: datetime,
    *,
    expired: bool = False,
) -> None:
    # Expired/disconnected attempts consume a full allowance conservatively. Live completion
    # uses server elapsed wall time; no client-supplied zero/negative usage or CPU estimate.
    elapsed = max(1, math.ceil((now - attempt.started_at).total_seconds() * 1000))
    used = min(job.reserved_ms, job.wall_ms if expired else min(job.wall_ms, elapsed))
    for budget in budgets:
        budget.reserved_ms -= used
        budget.spent_ms += used
        budget.active_count -= 1
        budget.active_memory_mib -= job.memory_mib
    job.reserved_ms -= used
    job.spent_ms += used
    attempt.charged_ms = used
    ledger(session, job, "CHARGE", -used, used, now, attempt.id)


class PostgresPlanRepository(ScopedRepository):
    def persist(self, plan: AnalysisPlan) -> FrozenPlan:
        from fea_backend.infrastructure.db.repositories import PostgresRevisionRepository

        if (
            plan_hash(plan) != plan.plan_hash
            or plan.execution is None
            or plan.execution.test_only
            or (plan.execution.settings.postprocessing is None and plan.execution.modal is None)
        ):
            raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen production plan required")
        revisions = PostgresRevisionRepository(self.session, self.scope)
        revision = revisions.get(self.scope, plan.revision_id)
        if revision.content_hash != plan.revision_hash:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen revision differs")
        now = server_now(self.session)
        self.session.add(
            PlanRow(
                id=plan.plan_id,
                tenant_id=self.scope.tenant_id,
                project_id=self.scope.project_id,
                model_id=revisions.describe(plan.revision_id).model_id,
                revision_id=plan.revision_id,
                created_by=self.scope.principal_id,
                plan_hash=plan.plan_hash,
                payload=plan.model_dump(mode="json"),
                created_at=now,
            )
        )
        self.session.flush()
        return FrozenPlan(
            plan=plan, created_at=now, expires_at=now + timedelta(seconds=PLAN_VALIDITY_SECONDS)
        )

    def record(self, plan_id: UUID) -> FrozenPlan:
        plan = self.get(self.scope, plan_id)
        created = self.session.scalar(
            select(PlanRow.created_at).where(
                PlanRow.id == plan_id,
                PlanRow.tenant_id == self.scope.tenant_id,
                PlanRow.project_id == self.scope.project_id,
            )
        )
        assert created is not None
        return FrozenPlan(
            plan=plan,
            created_at=created,
            expires_at=created + timedelta(seconds=PLAN_VALIDITY_SECONDS),
        )

    def get(self, scope: ProjectScope, plan_id: UUID) -> AnalysisPlan:
        if scope != self.scope:
            raise BackendError("SCOPE_MISMATCH", "Plan scope differs from transaction")
        row = self.session.scalar(
            select(PlanRow).where(
                PlanRow.id == plan_id,
                PlanRow.tenant_id == scope.tenant_id,
                PlanRow.project_id == scope.project_id,
            )
        )
        if row is None:
            raise self.not_found()
        plan = AnalysisPlan.model_validate(row.payload)
        if plan.plan_hash != row.plan_hash or plan_hash(plan) != row.plan_hash:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Persisted plan hash differs")
        return plan


class PostgresJobRepository(ScopedRepository):
    def _row(self, job_id: UUID, *, locked: bool = False) -> JobRow:
        query = select(JobRow).where(
            JobRow.id == job_id,
            JobRow.tenant_id == self.scope.tenant_id,
            JobRow.project_id == self.scope.project_id,
        )
        row = self.session.scalar(query.with_for_update() if locked else query)
        if row is None:
            raise self.not_found()
        return row

    def idempotent(self, key_hash: str, request_hash: str) -> AnalysisJob | None:
        row = self.session.scalar(
            select(JobRow).where(
                JobRow.tenant_id == self.scope.tenant_id,
                JobRow.project_id == self.scope.project_id,
                JobRow.created_by == self.scope.principal_id,
                JobRow.key_hash == key_hash,
            )
        )
        if row is not None and row.request_hash != request_hash:
            raise BackendError("IDEMPOTENCY_CONFLICT", "Key is already bound to another request")
        return None if row is None else job_view(row)

    def submit(
        self,
        plan: AnalysisPlan,
        identity: AuthenticatedIdentity,
        key_hash: str,
        request_hash: str,
        options: JobOptions,
        policy: QueuePolicy,
        *,
        require_unexpired_plan: bool = False,
        export: FrozenExport | None = None,
        spectrum: FrozenSpectrumTask | None = None,
        spectrum_export: FrozenSpectrumExport | None = None,
        dependency: FrozenSpectrumDependency | None = None,
        history: FrozenHistoryTask | None = None,
        pdelta: FrozenPDeltaTask | None = None,
        axial: FrozenAxialTask | None = None,
        material_static: FrozenMaterialStaticTask | None = None,
        direct_history: FrozenDirectTask | None = None,
    ) -> AnalysisJob:
        if sum(v is not None for v in (export, spectrum, spectrum_export, dependency, history, pdelta, axial, material_static, direct_history)) > 1:
            raise BackendError("JOB_TASK_INVALID", "Exactly one task payload is permitted")
        if direct_history is not None:
            direct_history = FrozenDirectTask.model_validate(direct_history.model_dump(mode="json"))
            if (plan.request.kind != "linear_static" or plan.execution is None
                    or direct_history.source_plan_id != plan.plan_id or direct_history.source_plan_hash != plan.plan_hash
                    or direct_history.revision_id != plan.revision_id or direct_history.compiled_hash != plan.execution.compiled_hash
                    or direct_history.wall_time_seconds > plan.execution.budgets.wall_time_seconds
                    or direct_history.memory_mib > plan.execution.budgets.memory_mib or options.max_attempts != 1):
                raise BackendError("DIRECT_HISTORY_TASK_INVALID", "Direct model/resources differ from frozen input scope")
        if material_static is not None:
            material_static = FrozenMaterialStaticTask.model_validate(material_static.model_dump(mode="json"))
            settings = material_static.definition.settings
            cases = {settings.case_id} | ({settings.preload_case_id} if settings.preload_case_id else set())
            if (plan.request.kind != "linear_static" or plan.execution is None
                    or material_static.source_plan_id != plan.plan_id or material_static.source_plan_hash != plan.plan_hash
                    or material_static.revision_id != plan.revision_id or material_static.compiled_hash != plan.execution.compiled_hash
                    or not cases <= set(plan.request.case_ids)
                    or material_static.wall_time_seconds > plan.execution.budgets.wall_time_seconds
                    or material_static.memory_mib > plan.execution.budgets.memory_mib or options.max_attempts != 1):
                raise BackendError("MATERIAL_STATIC_TASK_INVALID", "Material-static model/load/resources differ")
        if axial is not None:
            axial = FrozenAxialTask.model_validate(axial.model_dump(mode="json"))
            if (plan.request.kind != "linear_static" or plan.execution is None
                    or axial.source_plan_id != plan.plan_id or axial.source_plan_hash != plan.plan_hash
                    or axial.revision_id != plan.revision_id or axial.compiled_hash != plan.execution.compiled_hash
                    or not set(axial.settings.case_ids) <= set(plan.request.case_ids)
                    or axial.wall_time_seconds > plan.execution.budgets.wall_time_seconds
                    or axial.memory_mib > plan.execution.budgets.memory_mib or options.max_attempts != 1):
                raise BackendError("UNILATERAL_TASK_INVALID", "Axial model/load/resources differ")
        if pdelta is not None:
            pdelta = FrozenPDeltaTask.model_validate(pdelta.model_dump(mode="json"))
            if (
                plan.request.kind != "linear_static" or plan.execution is None
                or pdelta.source_plan_id != plan.plan_id or pdelta.source_plan_hash != plan.plan_hash
                or pdelta.revision_id != plan.revision_id or pdelta.compiled_hash != plan.execution.compiled_hash
                or not set(pdelta.settings.case_ids) <= set(plan.request.case_ids)
                or pdelta.wall_time_seconds > plan.execution.budgets.wall_time_seconds
                or pdelta.memory_mib > plan.execution.budgets.memory_mib
                or options.max_attempts != 1
            ):
                raise BackendError("PDELTA_TASK_INVALID", "P-Delta model/load/resources differ")
        if history is not None:
            history = FrozenHistoryTask.model_validate(history.model_dump(mode="json"))
            if (
                plan.request.kind != "modal" or plan.execution is None
                or history.query.modal.revision_id != plan.revision_id
                or history.wall_time_seconds > plan.execution.budgets.wall_time_seconds
                or history.memory_mib > plan.execution.budgets.memory_mib
            ):
                raise BackendError("HISTORY_TASK_INVALID", "History parent/resources differ")
        if dependency is not None:
            if (
                spectrum is not None
                or spectrum_export is not None
                or export is not None
                or plan.request.kind != "modal"
                or plan.execution is None
                or dependency.source_plan_hash != plan.plan_hash
                or dependency.query.modal.revision_id != plan.revision_id
                or dependency.wall_time_seconds > plan.execution.budgets.wall_time_seconds
                or dependency.memory_mib > plan.execution.budgets.memory_mib
            ):
                raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Frozen parent/resources differ")
        if spectrum_export is not None:
            spectrum_export = FrozenSpectrumExport.model_validate(
                spectrum_export.model_dump(mode="json")
            )
            if (
                spectrum is not None
                or export is not None
                or plan.request.kind != "modal"
                or spectrum_export.source.source.job.plan_id != plan.plan_id
                or spectrum_export.source.source.job.plan_hash != plan.plan_hash
            ):
                raise BackendError("SPECTRUM_EXPORT_SOURCE_INVALID", "Export source plan differs")
        if spectrum is not None:
            spectrum = FrozenSpectrumTask.model_validate(spectrum.model_dump(mode="json"))
            if (
                export is not None
                or plan.request.kind != "modal"
                or plan.execution is None
                or spectrum.query.modal.revision_id != plan.revision_id
                or spectrum.wall_time_seconds > plan.execution.budgets.wall_time_seconds
                or spectrum.memory_mib > plan.execution.budgets.memory_mib
            ):
                raise BackendError("SPECTRUM_TASK_INVALID", "Spectrum parent/resources differ")
        if plan.execution is None or plan.execution.test_only or plan.plan_hash != plan_hash(plan):
            raise BackendError("PLAN_INTEGRITY_INVALID", "A verified frozen plan is required")
        if (
            identity.principal_id,
            identity.credential_id,
            identity.identity_binding_id,
            identity.expires_at,
        ) != (
            self.scope.principal_id,
            self.scope.credential_id,
            self.scope.identity_binding_id,
            self.scope.identity_expires_at,
        ):
            raise BackendError("SCOPE_MISMATCH", "Job identity differs from trusted scope")
        self.session.execute(
            insert(TenantBudgetRow)
            .values(
                tenant_id=self.scope.tenant_id,
                budget_ms=policy.tenant_budget_ms,
                concurrency_limit=policy.tenant_concurrency,
                memory_limit_mib=policy.tenant_memory_mib,
                open_limit=policy.tenant_open_limit,
            )
            .on_conflict_do_nothing()
        )
        # Lock tenant before creating/locking project, consistently with worker and cancellation.
        self.session.scalar(
            select(TenantBudgetRow)
            .where(TenantBudgetRow.tenant_id == self.scope.tenant_id)
            .with_for_update()
        )
        existing = self.idempotent(key_hash, request_hash)
        if existing is not None:
            return existing
        self.session.execute(
            insert(ProjectBudgetRow)
            .values(
                tenant_id=self.scope.tenant_id,
                project_id=self.scope.project_id,
                budget_ms=policy.project_budget_ms,
                concurrency_limit=policy.project_concurrency,
                memory_limit_mib=policy.project_memory_mib,
                open_limit=policy.project_open_limit,
            )
            .on_conflict_do_nothing()
        )
        budgets = lock_budgets(self.session, self.scope.tenant_id, self.scope.project_id)
        wall_ms = (
            EXPORT_WALL_MS
            if export or spectrum_export
            else math.ceil(plan.execution.budgets.wall_time_seconds * 1000)
        )
        memory = (
            EXPORT_MEMORY_MIB
            if export or spectrum_export
            else math.ceil(plan.execution.budgets.memory_mib)
        )
        if spectrum is not None:
            wall_ms = math.ceil(spectrum.wall_time_seconds * 1000)
            memory = spectrum.memory_mib
        if dependency is not None:
            wall_ms = math.ceil(dependency.wall_time_seconds * 1000)
            memory = dependency.memory_mib
        reserve = wall_ms * options.max_attempts
        if history is not None:
            wall_ms = math.ceil(history.wall_time_seconds * 1000)
            memory = history.memory_mib
            reserve = wall_ms * options.max_attempts
        if pdelta is not None:
            wall_ms = math.ceil(pdelta.wall_time_seconds * 1000)
            memory = pdelta.memory_mib
            reserve = wall_ms * options.max_attempts
        if axial is not None:
            wall_ms = math.ceil(axial.wall_time_seconds * 1000)
            memory = axial.memory_mib
            reserve = wall_ms * options.max_attempts
        if material_static is not None:
            wall_ms = math.ceil(material_static.wall_time_seconds * 1000)
            memory = material_static.memory_mib
            reserve = wall_ms * options.max_attempts
        if direct_history is not None:
            wall_ms = math.ceil(direct_history.wall_time_seconds * 1000)
            memory = direct_history.memory_mib
            reserve = wall_ms * options.max_attempts
        for budget in budgets:
            if (
                budget.reserved_ms + budget.spent_ms + reserve > budget.budget_ms
                or budget.open_count >= budget.open_limit
                or memory > budget.memory_limit_mib
            ):
                raise BackendError("QUEUE_BUDGET_EXCEEDED", "Queue reservation exceeds limits")
        stored = self.session.scalar(
            select(PlanRow).where(
                PlanRow.id == plan.plan_id,
                PlanRow.tenant_id == self.scope.tenant_id,
                PlanRow.project_id == self.scope.project_id,
            )
        )
        if require_unexpired_plan:
            if stored is None:
                raise self.not_found()
            if stored.created_at + timedelta(seconds=PLAN_VALIDITY_SECONDS) <= server_now(
                self.session
            ):
                raise BackendError(
                    "PLAN_EXPIRED", "Create and review a fresh plan before submission"
                )
        if stored is not None and (
            stored.plan_hash != plan.plan_hash or stored.payload != plan.model_dump(mode="json")
        ):
            raise BackendError("PLAN_INTEGRITY_INVALID", "Persisted plan content differs")
        # RevisionRepository describes the scoped immutable parent; no mutable draft is read.
        from fea_backend.infrastructure.db.repositories import PostgresRevisionRepository

        revisions = PostgresRevisionRepository(self.session, self.scope)
        snapshot = revisions.get(self.scope, plan.revision_id)
        if snapshot.content_hash != plan.revision_hash:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen revision hash differs")
        now = server_now(self.session)
        if stored is None:
            self.session.add(
                PlanRow(
                    id=plan.plan_id,
                    tenant_id=self.scope.tenant_id,
                    project_id=self.scope.project_id,
                    model_id=revisions.describe(plan.revision_id).model_id,
                    revision_id=plan.revision_id,
                    created_by=self.scope.principal_id,
                    plan_hash=plan.plan_hash,
                    payload=plan.model_dump(mode="json"),
                    created_at=now,
                )
            )
        self.session.flush()
        row = JobRow(
            kind="direct_history" if direct_history else "material_static" if material_static else "unilateral_axial" if axial else "p_delta" if pdelta else "modal_history" if history else "spectrum_export"
            if spectrum_export
            else "response_spectrum"
            if spectrum or dependency
            else "result_export"
            if export
            else "analysis",
            source_result_id=history.source_result_id if history else spectrum_export.source_result_id
            if spectrum_export
            else spectrum.source_result_id
            if spectrum
            else None,
            source_job_id=spectrum_export.source_job_id
            if spectrum_export
            else dependency.source_job_id
            if dependency
            else None,
            dependency_payload=dependency.model_dump(mode="json") if dependency else None,
            task_payload=(
                direct_history.model_dump(mode="json") if direct_history else material_static.model_dump(mode="json") if material_static else axial.model_dump(mode="json") if axial else pdelta.model_dump(mode="json") if pdelta else history.model_dump(mode="json") if history else spectrum_export.model_dump(mode="json")
                if spectrum_export
                else spectrum.model_dump(mode="json")
                if spectrum
                else export.model_dump(mode="json")
                if export
                else None
            ),
            id=uuid4(),
            tenant_id=self.scope.tenant_id,
            project_id=self.scope.project_id,
            revision_id=plan.revision_id,
            plan_id=plan.plan_id,
            plan_hash=plan.plan_hash,
            created_by=self.scope.principal_id,
            identity=identity.model_dump(mode="json"),
            key_hash=key_hash,
            request_hash=request_hash,
            resource_class=options.resource_class,
            max_attempts=options.max_attempts,
            wall_ms=wall_ms,
            memory_mib=memory,
            reserved_ms=reserve,
            spent_ms=0,
            state="queued",
            phase=None,
            attempt_count=0,
            fencing_token=0,
            event_sequence=0,
            active_attempt_id=None,
            created_at=now,
            available_at=now,
        )
        for budget in budgets:
            budget.reserved_ms += reserve
            budget.open_count += 1
        # Insert the parent before adding dependent event/ledger rows.
        self.session.add(row)
        row.event_sequence = 1
        self.session.flush()
        self.session.add(
            EventRow(
                tenant_id=row.tenant_id,
                project_id=row.project_id,
                job_id=row.id,
                sequence=1,
                attempt_id=None,
                state="queued",
                phase=None,
                code="SUBMITTED",
                created_at=now,
            )
        )
        ledger(self.session, row, "RESERVE", reserve, 0, now)
        self.session.flush()
        return job_view(row)

    def get(self, job_id: UUID) -> AnalysisJob:
        return job_view(self._row(job_id))

    def history_status(self, job_id: UUID) -> HistoryStatus:
        row = self._row(job_id)
        if row.kind != "modal_history" or row.task_payload is None:
            raise self.not_found()
        return HistoryStatus(
            job=job_view(row), source=FrozenHistoryTask.model_validate(row.task_payload),
            output=HistoryTaskOutput.model_validate(row.task_output) if row.task_output else None,
        )

    def pdelta_status(self, job_id: UUID) -> PDeltaStatus:
        row = self._row(job_id)
        if row.kind != "p_delta" or row.task_payload is None:
            raise self.not_found()
        return PDeltaStatus(job=job_view(row), source=FrozenPDeltaTask.model_validate(row.task_payload),
            output=PDeltaTaskOutput.model_validate(row.task_output) if row.task_output else None,
            diagnostic=PDeltaJobDiagnostic.model_validate(row.task_diagnostic) if row.task_diagnostic else None)

    def direct_history_status(self, job_id: UUID) -> DirectStatus:
        row = self._row(job_id)
        if row.kind != "direct_history" or row.task_payload is None:
            raise self.not_found()
        return DirectStatus(job=job_view(row), source=FrozenDirectTask.model_validate(row.task_payload),
            output=DirectTaskOutput.model_validate(row.task_output) if row.task_output else None,
            diagnostic=DirectJobDiagnostic.model_validate(row.task_diagnostic) if row.task_diagnostic else None)

    def material_static_status(self, job_id: UUID) -> MaterialStaticStatus:
        row = self._row(job_id)
        if row.kind != "material_static" or row.task_payload is None:
            raise self.not_found()
        return MaterialStaticStatus(job=job_view(row), source=FrozenMaterialStaticTask.model_validate(row.task_payload),
            output=MaterialStaticTaskOutput.model_validate(row.task_output) if row.task_output else None,
            diagnostic=MaterialStaticJobDiagnostic.model_validate(row.task_diagnostic) if row.task_diagnostic else None)

    def axial_status(self, job_id: UUID) -> AxialStatus:
        row = self._row(job_id)
        if row.kind != "unilateral_axial" or row.task_payload is None:
            raise self.not_found()
        return AxialStatus(job=job_view(row), source=FrozenAxialTask.model_validate(row.task_payload),
            output=AxialTaskOutput.model_validate(row.task_output) if row.task_output else None,
            diagnostic=AxialJobDiagnostic.model_validate(row.task_diagnostic) if row.task_diagnostic else None)

    def export_status(self, job_id: UUID) -> ExportStatus:
        row = self._row(job_id)
        if row.kind != "result_export" or row.task_payload is None:
            raise self.not_found()
        return ExportStatus(
            job=job_view(row),
            source=FrozenExport.model_validate(row.task_payload),
            output=ExportOutput.model_validate(row.task_output) if row.task_output else None,
        )

    def spectrum_export_status(self, job_id: UUID) -> SpectrumExportStatus:
        row = self._row(job_id)
        if row.kind != "spectrum_export" or row.task_payload is None:
            raise self.not_found()
        return SpectrumExportStatus(
            job=job_view(row),
            source=FrozenSpectrumExport.model_validate(row.task_payload),
            output=SpectrumExportOutput.model_validate(row.task_output)
            if row.task_output
            else None,
        )

    def spectrum_waiting_status(self, job_id: UUID) -> SpectrumWaitingStatus:
        row = self._row(job_id)
        if row.kind != "response_spectrum" or row.dependency_payload is None:
            raise BackendError("RESOURCE_NOT_FOUND", "Spectrum dependency not found")
        return SpectrumWaitingStatus(
            job=job_view(row),
            dependency=FrozenSpectrumDependency.model_validate(row.dependency_payload),
            resolved=FrozenSpectrumTask.model_validate(row.task_payload)
            if row.task_payload
            else None,
            output=SpectrumTaskOutput.model_validate(row.task_output) if row.task_output else None,
        )

    def spectrum_status(self, job_id: UUID) -> SpectrumStatus:
        row = self._row(job_id)
        if row.kind != "response_spectrum":
            raise self.not_found()
        if row.task_payload is None:
            raise BackendError("SPECTRUM_DEPENDENCY_WAITING", "Modal dependency is unresolved")
        return SpectrumStatus(
            job=job_view(row),
            source=FrozenSpectrumTask.model_validate(row.task_payload),
            output=SpectrumTaskOutput.model_validate(row.task_output) if row.task_output else None,
        )

    def list(self, limit: int, cursor: str | None, state: str | None) -> JobPage:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise BackendError("PAGINATION_INVALID", "Job limit must be between 1 and 100")
        binding = f"jobs:{self.scope.tenant_id}:{self.scope.project_id}:{state}"
        query = select(JobRow).where(
            JobRow.tenant_id == self.scope.tenant_id, JobRow.project_id == self.scope.project_id
        )
        if state is not None:
            query = query.where(JobRow.state == state)
        if cursor is not None:
            try:
                stamp, identifier = decode_cursor(cursor, binding).split("|", 1)
                when, uid = datetime.fromisoformat(stamp), UUID(identifier)
                if when.tzinfo is None:
                    raise ValueError
            except ValueError:
                raise BackendError("CURSOR_INVALID", "Invalid job cursor position") from None
            query = query.where(
                (JobRow.created_at < when) | ((JobRow.created_at == when) & (JobRow.id < uid))
            )
        rows = tuple(
            self.session.scalars(
                query.order_by(JobRow.created_at.desc(), JobRow.id.desc()).limit(limit + 1)
            )
        )
        page = rows[:limit]
        next_cursor = (
            encode_cursor(binding, f"{page[-1].created_at.isoformat()}|{page[-1].id}")
            if len(rows) > limit
            else None
        )
        return JobPage(items=tuple(job_view(row) for row in page), next_cursor=next_cursor)

    def plan(self, job_id: UUID) -> AnalysisPlan:
        row = self._row(job_id)
        return PostgresPlanRepository(self.session, self.scope).get(self.scope, row.plan_id)

    def events(self, job_id: UUID, after: int = 0, limit: int = 100) -> tuple[JobEvent, ...]:
        self._row(job_id)
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 1000:
            raise BackendError("PAGINATION_INVALID", "Invalid event cursor or limit")
        rows = self.session.scalars(
            select(EventRow)
            .where(
                EventRow.job_id == job_id,
                EventRow.tenant_id == self.scope.tenant_id,
                EventRow.project_id == self.scope.project_id,
                EventRow.sequence > after,
            )
            .order_by(EventRow.sequence)
            .limit(limit)
        )
        return tuple(
            JobEvent.model_validate({name: getattr(row, name) for name in JobEvent.model_fields})
            for row in rows
        )

    def cancel(self, job_id: UUID) -> AnalysisJob:
        budgets = lock_budgets(self.session, self.scope.tenant_id, self.scope.project_id)
        job = self._row(job_id, locked=True)
        now = server_now(self.session)
        if job.state in {"queued", "retry_wait"}:
            terminal(self.session, job, budgets, "cancelled", "CANCELLED_BEFORE_START", now)
        elif job.state == "running":
            job.state = "cancel_requested"
            event(self.session, job, "CANCEL_REQUESTED", now, job.active_attempt_id)
        self.session.flush()
        return job_view(job)

    def budgets(self) -> tuple[BudgetSnapshot, BudgetSnapshot]:
        rows = lock_budgets(self.session, self.scope.tenant_id, self.scope.project_id)

        def view(row: Budget) -> BudgetSnapshot:
            return BudgetSnapshot.model_validate(
                {name: getattr(row, name, None) for name in BudgetSnapshot.model_fields}
            )

        return view(rows[0]), view(rows[1])

    def authorize_artifact(self, job_id: UUID, attempt_id: UUID, revision_id: UUID) -> None:
        row = self._row(job_id)
        attempt = self.session.scalar(
            select(AttemptRow).where(
                AttemptRow.id == attempt_id,
                AttemptRow.job_id == job_id,
                AttemptRow.tenant_id == self.scope.tenant_id,
                AttemptRow.project_id == self.scope.project_id,
            )
        )
        now = server_now(self.session)
        if (
            row.created_by != self.scope.principal_id
            or row.revision_id != revision_id
            or row.active_attempt_id != attempt_id
            or row.state != "running"
            or attempt is None
            or attempt.state != "running"
            or attempt.lease_expires_at <= now
        ):
            raise BackendError("JOB_OWNERSHIP_LOST", "Artifact requires a live owned attempt")
