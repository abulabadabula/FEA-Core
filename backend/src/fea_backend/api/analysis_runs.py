"""Starting/resuming a run is explicit. Reads never submit or dispatch tasks."""

from uuid import UUID

from fastapi import APIRouter, Request

from fea_backend.api.jobs import Identity, Jobs
from fea_backend.application.jobs.runs import RunService
from fea_backend.domain.analysis_runs import RunRequest, RunStatus

router = APIRouter(prefix="/api/v1/projects/{project_id}/analysis-runs")


def advance(
    service: RunService, identity: Identity, project: UUID, run: UUID, request: Request
) -> RunStatus:
    job = service.advance(identity, project, run)
    settings = request.app.state.settings
    if (
        job is not None
        and job.state in {"queued", "retry_wait"}
        and settings.execution_mode == "vercel"
    ):
        from fea_backend.workers.cloud.dispatch import notify

        notify(service.jobs, identity, job, settings)
    return service.status(identity, project, run)


@router.post("", status_code=202)
def start_run(
    project_id: UUID, body: RunRequest, identity: Identity, jobs: Jobs, request: Request
) -> RunStatus:
    service = RunService(jobs)
    service.register(identity, project_id, body)
    return advance(service, identity, project_id, body.run_id, request)


@router.get("/{run_id}")
def run_status(project_id: UUID, run_id: UUID, identity: Identity, jobs: Jobs) -> RunStatus:
    return RunService(jobs).status(identity, project_id, run_id)


@router.post("/{run_id}/resume")
def resume_run(
    project_id: UUID, run_id: UUID, identity: Identity, jobs: Jobs, request: Request
) -> RunStatus:
    service = RunService(jobs)
    service.pause(identity, project_id, run_id, None)
    return advance(service, identity, project_id, run_id, request)


@router.post("/{run_id}/pause")
def pause_run(project_id: UUID, run_id: UUID, identity: Identity, jobs: Jobs) -> RunStatus:
    service = RunService(jobs)
    service.pause(identity, project_id, run_id, "RUN_PAUSED")
    return service.status(identity, project_id, run_id)
