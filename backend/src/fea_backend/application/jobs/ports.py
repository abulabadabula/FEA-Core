from fea_backend.domain.material_static_diagnostics import MaterialStaticFailureReport, MaterialStaticJobDiagnostic
from fea_backend.domain.axial_diagnostics import AxialFailureReport, AxialJobDiagnostic
from fea_backend.domain.pdelta_diagnostics import PDeltaFailureReport, PDeltaJobDiagnostic
from fea_backend.domain.direct_diagnostics import DirectFailureReport
from fea_backend.domain.direct_history_task import FrozenDirectTask, DirectStatus
from collections.abc import Callable
from typing import Protocol
from uuid import UUID

from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.exports import ExportStatus, FrozenExport
from fea_backend.domain.history_task import FrozenHistoryTask, HistoryStatus
from fea_backend.domain.pdelta_task import FrozenPDeltaTask, PDeltaStatus
from fea_backend.domain.material_static_task import FrozenMaterialStaticTask, MaterialStaticStatus
from fea_backend.domain.unilateral_task import FrozenAxialTask, AxialStatus
from fea_backend.domain.jobs import (
    AnalysisJob,
    BudgetSnapshot,
    ExecutionAuthorization,
    JobEvent,
    JobLease,
    JobOptions,
    LeaseToken,
    Phase,
    QueuePolicy,
)
from fea_backend.domain.queries import JobPage
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.spectrum_exports import (
    FrozenSpectrumExport,
    SpectrumExportStatus,
)
from fea_backend.domain.spectrum_queries import SpectrumStatus
from fea_backend.domain.spectrum_task import FrozenSpectrumTask
from fea_backend.domain.spectrum_waiting import FrozenSpectrumDependency, SpectrumWaitingStatus

ExecutionCheck = Callable[[ExecutionAuthorization], None]


class JobRepository(Protocol):
    def idempotent(self, key_hash: str, request_hash: str) -> AnalysisJob | None: ...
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
    ) -> AnalysisJob: ...
    def spectrum_waiting_status(self, job_id: UUID) -> SpectrumWaitingStatus: ...
    def export_status(self, job_id: UUID) -> ExportStatus: ...
    def spectrum_export_status(self, job_id: UUID) -> SpectrumExportStatus: ...
    def spectrum_status(self, job_id: UUID) -> SpectrumStatus: ...
    def history_status(self, job_id: UUID) -> HistoryStatus: ...
    def pdelta_status(self, job_id: UUID) -> PDeltaStatus: ...
    def direct_history_status(self, job_id: UUID) -> DirectStatus: ...
    def material_static_status(self, job_id: UUID) -> MaterialStaticStatus: ...
    def axial_status(self, job_id: UUID) -> AxialStatus: ...
    def list(self, limit: int, cursor: str | None, state: str | None) -> JobPage: ...
    def get(self, job_id: UUID) -> AnalysisJob: ...
    def plan(self, job_id: UUID) -> AnalysisPlan: ...
    def events(self, job_id: UUID, after: int = 0, limit: int = 100) -> tuple[JobEvent, ...]: ...
    def cancel(self, job_id: UUID) -> AnalysisJob: ...
    def budgets(self) -> tuple[BudgetSnapshot, BudgetSnapshot]: ...
    def authorize_artifact(self, job_id: UUID, attempt_id: UUID, revision_id: UUID) -> None: ...


class WorkerQueue(Protocol):
    """Each command owns one short DB transaction; never a numeric loop or memory queue."""

    def bind_spectrum(self, token: LeaseToken, task: FrozenSpectrumTask) -> JobLease: ...
    def claim(self, worker_id: UUID, check: ExecutionCheck) -> JobLease | None: ...
    def execution_authorization(self, token: LeaseToken) -> ExecutionAuthorization: ...
    def heartbeat(
        self, token: LeaseToken, check: ExecutionCheck, phase: Phase | None = None
    ) -> JobLease: ...
    def fail(self, token: LeaseToken, code: str, *, diagnostic: DirectFailureReport | PDeltaFailureReport | AxialFailureReport | MaterialStaticFailureReport | None = None) -> AnalysisJob: ...
    def acknowledge_cancel(self, token: LeaseToken) -> AnalysisJob: ...
    def reap(self, limit: int = 100) -> tuple[UUID, ...]: ...
