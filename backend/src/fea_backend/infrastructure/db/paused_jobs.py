"""Read/cancel existing jobs, but never reserve or insert a new background task."""

from typing import Any

from fea_backend.domain.jobs import AnalysisJob
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.jobs import PostgresJobRepository


class PausedJobRepository(PostgresJobRepository):
    def submit(self, *args: Any, **kwargs: Any) -> AnalysisJob:
        raise BackendError(
            "CLOUD_ANALYSIS_PAUSED", "Cloud background tasks are disabled; use local execution"
        )
