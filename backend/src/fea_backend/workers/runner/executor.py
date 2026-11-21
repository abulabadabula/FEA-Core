"""The credential-free numerical boundary shared by local and cloud workers."""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from fea_backend.domain.execution import (
    AnyResultHeader,
    ProcessMeasurements,
    ProgressEvent,
    SolveContext,
)


class NumericalExecutor(Protocol):
    def __call__(
        self,
        context: SolveContext,
        directory: Path,
        cancel: Callable[[], bool] = ...,
        progress: Callable[[ProgressEvent], None] = ...,
    ) -> tuple[AnyResultHeader, ProcessMeasurements]: ...
