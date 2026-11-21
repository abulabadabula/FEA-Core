"""One adapter protocol, reused by application ports. No engine-private types."""

from typing import Protocol
from uuid import UUID

from fea_backend.domain.contracts import (
    AnalysisModel,
    AnalysisPlan,
    ModalBundle,
    RawResult,
    ResultBundle,
    ResultManifest,
    SolverCapabilities,
)
from fea_backend.domain.models import Contract, Issue
from fea_backend.domain.planning import SolverOption


class PreparedAnalysis(Contract):
    model: AnalysisModel
    plan: AnalysisPlan
    # Adapter-owned serialization, never pickle or executable user input.
    payload: bytes = b""


class SolverAdapter(Protocol):
    def initialize(self) -> None: ...
    def capabilities(self) -> SolverCapabilities: ...
    def validate(
        self, model: AnalysisModel, options: tuple[SolverOption, ...]
    ) -> tuple[Issue, ...]: ...
    def prepare(self, model: AnalysisModel, plan: AnalysisPlan) -> PreparedAnalysis: ...
    def solve(self, prepared: PreparedAnalysis, attempt_id: UUID) -> RawResult: ...
    def normalize_results(
        self,
        raw: RawResult,
        manifest: ResultManifest,
        *,
        model: AnalysisModel | None = None,
        plan: AnalysisPlan | None = None,
    ) -> ResultBundle | ModalBundle: ...
