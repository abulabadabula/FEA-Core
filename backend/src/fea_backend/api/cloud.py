"""Independent server-authenticated compensation, never creates a Sandbox."""

import hmac
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request

from fea_backend.api.jobs import Identity, Jobs
from fea_backend.config import Settings
from fea_backend.domain.analysis_runs import CleanedAnalysisRun
from fea_backend.workers.cloud.dispatch import compensate
from fea_backend.workers.cloud.login_cleanup import cleanup_login_runs

router = APIRouter(prefix="/api/v1/internal/cloud")
login_router = APIRouter(prefix="/api/v1/auth")


@login_router.post("/analysis-cleanup")
def cleanup_analysis(
    request: Request, identity: Identity, jobs: Jobs
) -> tuple[CleanedAnalysisRun, ...]:
    return cleanup_login_runs(jobs, identity, request.app.state.settings)


@router.post("/compensate")
def cloud_compensate(
    request: Request, authorization: Annotated[str, Header()] = ""
) -> dict[str, int]:
    settings: Settings = request.app.state.settings
    expected = settings.cloud_compensation_key
    if expected is None or not hmac.compare_digest(
        authorization, "Bearer " + expected.get_secret_value()
    ):
        raise HTTPException(401, "Cloud compensation authorization required")
    return compensate(settings)
