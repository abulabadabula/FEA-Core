"""Resolve the actual published modal parent before the ordinary spectrum runner."""

from fea_backend.application.jobs.ports import WorkerQueue
from fea_backend.application.jobs.service import JobService
from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.jobs import JobLease
from fea_backend.domain.spectrum_task import FrozenSpectrumTask
from fea_backend.domain.spectrum_waiting import FrozenSpectrumDependency
from fea_backend.errors import BackendError


def resolve_spectrum_dependency(
    queue: WorkerQueue,
    jobs: JobService,
    queries: ModalQueries,
    lease: JobLease,
) -> JobLease:
    pending = FrozenSpectrumDependency.model_validate(lease.dependency_payload)
    auth = queue.execution_authorization(lease.token)
    jobs.check_execution(auth)
    parent = jobs.get(auth.identity, auth.project_id, pending.source_job_id)
    if parent.state in {"failed", "cancelled", "cancel_requested"}:
        raise BackendError("SPECTRUM_DEPENDENCY_FAILED", "Modal parent did not publish")
    if parent.state != "succeeded":
        raise BackendError("SPECTRUM_DEPENDENCY_WAITING", "Modal parent is unfinished")
    try:
        result = queries.results.for_job_any(auth.identity, auth.project_id, parent.job_id)
    except BackendError as exc:
        if exc.code == "RESOURCE_NOT_FOUND":
            raise BackendError(
                "SPECTRUM_DEPENDENCY_UNAVAILABLE", "Modal result is unavailable"
            ) from None
        raise
    if not isinstance(result, PublishedModalResult) or parent.plan_hash != pending.source_plan_hash:
        raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Published modal identity differs")
    # Real coverage/period/repeated-mode checks happen only after actual modal publication.
    queries.spectrum_dependency(auth.identity, auth.project_id, result.result_id, pending.query)
    return queue.bind_spectrum(
        lease.token,
        FrozenSpectrumTask(
            source_result_id=result.result_id,
            source_manifest_checksum=result.manifest_artifact.checksum,
            source_raw_checksum=result.raw_artifact.checksum,
            query=pending.query,
            wall_time_seconds=pending.wall_time_seconds,
            memory_mib=pending.memory_mib,
        ),
    )
