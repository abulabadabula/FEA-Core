"""Persist intentions once; only the next task receives ordinary quota admission."""

from datetime import UTC, datetime
from uuid import UUID

from fea_backend.application.jobs.service import JobService
from fea_backend.domain.analysis_runs import (
    LOGIN_CLEANED,
    LOGIN_CLEANUP_PENDING,
    CleanedAnalysisRun,
    RunRequest,
    RunStatus,
)
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.nonlinear_cases import require_linear_case
from fea_backend.domain.queries import SubmitJobRequest
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError


class RunService:
    def __init__(self, jobs: JobService):
        self.jobs = jobs

    def register(self, identity: AuthenticatedIdentity, project: UUID, request: RunRequest) -> None:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        with self.jobs.work(scope) as work:
            try:
                existing = work.runs.get(request.run_id)
            except BackendError as exc:
                if exc.code != "RESOURCE_NOT_FOUND":
                    raise
            else:
                if existing["request"] != request.model_dump(mode="json"):
                    raise BackendError("IDEMPOTENCY_CONFLICT", "Run request differs")
                return
            cases: set[str] = set()
            linear_cases = []
            for entry in request.entries:
                frozen = work.plans.record(entry.plan_id)
                plan = frozen.plan
                if (
                    plan.revision_id != request.revision_id
                    or plan.plan_hash != entry.expected_plan_hash
                    or plan.request.kind not in {"linear_static", "modal"}
                    or len(plan.request.case_ids) != 1
                    or plan.request.case_ids[0] in cases
                    or frozen.expires_at <= datetime.now(UTC)
                ):
                    raise BackendError(
                        "RUN_BINDING_INVALID",
                        "Run requires current single-case plans on one revision",
                    )
                cases.add(plan.request.case_ids[0])
                if plan.request.kind == "linear_static":
                    linear_cases.append(plan.request.case_ids[0])
            if linear_cases:
                snapshot = work.revisions.get(scope, request.revision_id)
                require_linear_case(snapshot.canonical_json, linear_cases)
            work.runs.create(request)
            work.commit()

    def status(self, identity: AuthenticatedIdentity, project: UUID, run: UUID) -> RunStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "results:read")[1]
        with self.jobs.work(scope) as work:
            value = work.runs.get(run)
            request = RunRequest.model_validate(value["request"])
            jobs = tuple(work.jobs.get(UUID(job)) for job in value["job_ids"])
        failed = any(j.state in {"failed", "cancelled"} for j in jobs)
        completed = len(jobs) == len(request.entries) and all(j.state == "succeeded" for j in jobs)
        return RunStatus(
            request=request,
            jobs=(*jobs, *((None,) * (len(request.entries) - len(jobs)))),
            state="completed"
            if completed
            else "paused"
            if value["paused"] or failed
            else "running",
            error_code=value["error_code"]
            or (
                next(
                    (
                        j.error_code or "BATCH_TASK_STOPPED"
                        for j in jobs
                        if j.state in {"failed", "cancelled"}
                    ),
                    None,
                )
            ),
        )

    def pause(
        self, identity: AuthenticatedIdentity, project: UUID, run: UUID, code: str | None
    ) -> None:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        with self.jobs.work(scope) as work:
            state = work.runs.get(run, lock=True)
            if state["error_code"] in {LOGIN_CLEANUP_PENDING, LOGIN_CLEANED}:
                if code is None:
                    raise BackendError(LOGIN_CLEANED, "This interrupted run was cleared")
                return
            work.runs.pause(run, code)
            work.commit()

    def clear_stopped_run(
        self, identity: AuthenticatedIdentity, project: UUID, run: UUID
    ) -> CleanedAnalysisRun | None:
        scope = self.jobs.authorization.revalidate(identity, project, "project:manage")[1]
        with self.jobs.work(scope) as work:
            value = work.runs.get(run, lock=True)
            if not value["paused"] or value["error_code"] not in {
                LOGIN_CLEANUP_PENDING, LOGIN_CLEANED
            }:
                return None
            ids = tuple(UUID(job) for job in value["job_ids"])
            model = work.revisions.describe(UUID(value["request"]["revision_id"])).model_id
            if value["error_code"] == LOGIN_CLEANUP_PENDING:
                for descriptor in work.results.descriptors_for_jobs(ids):
                    work.results.tombstone(descriptor.result_id)
                work.runs.pause(run, LOGIN_CLEANED)
                work.commit()
            return CleanedAnalysisRun(run_id=run, project_id=project, model_id=model, job_ids=ids)

    def advance(
        self, identity: AuthenticatedIdentity, project: UUID, run: UUID
    ) -> AnalysisJob | None:
        value = self.status(identity, project, run)
        if value.state != "running":
            return None
        for index, job in enumerate(value.jobs):
            if job is not None:
                if job.state != "succeeded":
                    return job
                continue
            entry = value.request.entries[index]
            try:
                return self.jobs.submit_plan(
                    identity,
                    project,
                    SubmitJobRequest(
                        plan_id=entry.plan_id, expected_plan_hash=entry.expected_plan_hash
                    ),
                    str(entry.idempotency_key),
                    run_entry=(run, index),
                )
            except BackendError as exc:
                self.pause(identity, project, run, exc.code)
                raise
        return None
