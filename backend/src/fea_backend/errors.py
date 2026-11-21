"""Stable error codes; diagnostic messages must contain no secrets."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fea_backend.domain.models import Issue
    from fea_backend.domain.pdelta_diagnostics import PDeltaFailureReport
    from fea_backend.domain.direct_diagnostics import DirectFailureReport, DirectStepDiagnostic


class BackendError(Exception):
    def __init__(
        self, code: str, message: str, pointer: str = "", *, issues: tuple["Issue", ...] = ()
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.pointer = pointer
        self.issues = issues

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message, "pointer": self.pointer}


class DirectNumericalError(BackendError):
    def __init__(self, code: str, diagnostic: "DirectStepDiagnostic") -> None:
        super().__init__(code, "Direct nonlinear trial failed; no successful response published")
        self.diagnostic = diagnostic


class DirectAttemptError(BackendError):
    def __init__(self, code: str, report: "DirectFailureReport") -> None:
        super().__init__(code, "Bound direct-history failure trace available")
        self.report = report


class AxialAttemptError(BackendError):
    def __init__(self, code: str, report) -> None:
        super().__init__(code, "Bound unilateral failure trace available")
        self.report = report


class PDeltaAttemptError(BackendError):
    def __init__(self, code: str, report: "PDeltaFailureReport") -> None:
        super().__init__(code, "Bound P-Delta failed-step trace available")
        self.report = report


class MaterialStaticNumericalError(BackendError):
    def __init__(self, diagnostic) -> None:
        super().__init__(diagnostic.error_code,
            f"No committed result: {diagnostic.case_id}, static step {diagnostic.failed_step}, iteration {diagnostic.failed_iteration}")
        self.diagnostic = diagnostic


class MaterialStaticAttemptError(BackendError):
    def __init__(self, code: str, report) -> None:
        super().__init__(code, "Bound material-static failed-step trace available")
        self.report = report
