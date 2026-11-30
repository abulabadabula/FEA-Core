"""Freeze, reserve and submit; never prepare/solve or launch background computation."""

import json
import re
from uuid import UUID

from fea_backend.application.analysis_plans.service import AnalysisPlanService
from fea_backend.application.projects.service import WorkFactory
from fea_backend.application.security.service import AuthorizationService
from fea_backend.domain.contracts import AnalysisPlan, PlanInput
from fea_backend.domain.jobs import (
    AnalysisJob,
    ExecutionAuthorization,
    JobEvent,
    JobOptions,
    QueuePolicy,
)
from fea_backend.domain.queries import JobPage, SubmitJobRequest
from fea_backend.domain.nonlinear_cases import require_linear_case
from fea_backend.domain.results import PostprocessSettings
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.application.ports.repositories import UnitOfWork


class JobService:
    def __init__(
        self,
        authorization: AuthorizationService,
        work: WorkFactory,
        plans: AnalysisPlanService,
        policy: QueuePolicy | None = None,
    ) -> None:
        self.authorization, self.work, self.plans = authorization, work, plans
        self.policy = policy if policy is not None else QueuePolicy()

    def submit_plan(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        request: SubmitJobRequest,
        idempotency_key: str,
        *,
        run_entry: tuple[UUID, int] | None = None,
    ) -> AnalysisJob:
        scope = self.authorization.revalidate(identity, project_id, "analysis:submit")[1]
        self.authorization.revalidate(identity, project_id, "model:read")
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", idempotency_key) is None:
            raise BackendError(
                "IDEMPOTENCY_KEY_INVALID", "An 8–128 character opaque key is required"
            )
        key_hash = digest(idempotency_key.encode())
        request_hash = digest(
            json.dumps(
                request.model_dump(mode="json"),
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        )
        with self.work(scope) as uow:
            existing = uow.jobs.idempotent(key_hash, request_hash)
            if existing is not None:
                if run_entry is not None:
                    uow.runs.attach(*run_entry, existing.job_id)
                    uow.commit()
                return existing  # a committed retry survives plan expiry, after current auth
            frozen = uow.plans.record(request.plan_id)
            if frozen.plan.request.kind == "linear_static":
                snapshot = uow.revisions.get(scope, frozen.plan.revision_id)
                require_linear_case(snapshot.canonical_json, frozen.plan.request.case_ids)
        plan = frozen.plan
        self.plans.require_mesh_available(identity, project_id, plan)
        if plan.plan_hash != request.expected_plan_hash:
            raise BackendError("PLAN_HASH_CONFLICT", "Reviewed plan hash differs")
        caps = plan.solver
        installed = self.plans.registry.require(
            (caps.engine, caps.engine_version, caps.adapter_version)
        )
        limits = self.plans.limits(scope.tenant_id)
        if (
            plan.execution is None
            or plan.execution.test_only
            or installed.verification != plan.execution.verification
        ):
            raise BackendError("PINNED_ENGINE_UNAVAILABLE", "Frozen engine verification differs")
        if (
            plan.execution.budgets.memory_mib > limits.memory_mib
            or plan.execution.budgets.wall_time_seconds > limits.wall_time_seconds
            or plan.execution.budgets.max_dofs > limits.max_dofs
        ):
            raise BackendError("PLAN_LIMITS_CHANGED", "Review a fresh plan under current limits")
        scope = self.authorization.revalidate(identity, project_id, "analysis:submit")[1]
        with self.work(scope) as uow:
            if run_entry is not None:
                self.require_run_entry(uow, run_entry, request)
            job = uow.jobs.submit(
                plan,
                identity,
                key_hash,
                request_hash,
                request.options,
                self.policy,
                require_unexpired_plan=True,
            )
            if run_entry is not None:
                uow.runs.attach(*run_entry, job.job_id)
            uow.commit()
            return job

    @staticmethod
    def require_run_entry(uow: UnitOfWork, entry: tuple[UUID, int], request: SubmitJobRequest) -> None:
        run, index = entry
        value = uow.runs.get(run, lock=True)
        if value["paused"]:
            raise BackendError("RUN_PAUSED", "Run is paused")
        wanted = value["request"]["entries"][index]
        if wanted["plan_id"] != str(request.plan_id) or wanted["expected_plan_hash"] != request.expected_plan_hash:
            raise BackendError("RUN_BINDING_INVALID", "Run plan differs")
        if index > len(value["job_ids"]) or any(
            uow.jobs.get(UUID(job)).state != "succeeded" for job in value["job_ids"][:index]
        ):
            raise BackendError("RUN_ORDER_INVALID", "Previous tasks must succeed first")

    def list(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        *,
        limit: int = 25,
        cursor: str | None = None,
        state: str | None = None,
    ) -> JobPage:
        scope = self.authorization.revalidate(identity, project_id, "results:read")[1]
        with self.work(scope) as uow:
            return uow.jobs.list(limit, cursor, state)

    def submit(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision_id: UUID,
        request: PlanInput,
        idempotency_key: str,
        options: JobOptions | None = None,
    ) -> AnalysisJob:
        scope = self.authorization.require(identity, project_id, "analysis:submit")[1]
        options = options if options is not None else JobOptions()
        self.authorization.require(identity, project_id, "model:read")
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", idempotency_key) is None:
            raise BackendError(
                "IDEMPOTENCY_KEY_INVALID", "An 8–128 character opaque key is required"
            )
        key_hash = digest(idempotency_key.encode())
        request_hash = digest(
            json.dumps(
                dict(
                    revision_id=str(revision_id),
                    request=request.model_dump(mode="json"),
                    options=options.model_dump(mode="json"),
                ),
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        )
        with self.work(scope) as uow:
            existing = uow.jobs.idempotent(key_hash, request_hash)
            if existing is None and request.analysis.kind == "linear_static":
                snapshot = uow.revisions.get(scope, revision_id)
                require_linear_case(snapshot.canonical_json, request.analysis.case_ids)
        if existing is not None:
            return existing
        # Durable execution always freezes the actual shared normalization implementation.
        if request.settings.postprocessing is None and request.analysis.kind != "modal":
            request = request.model_copy(
                update={
                    "settings": request.settings.model_copy(
                        update={"postprocessing": PostprocessSettings()}
                    )
                }
            )
        preview = self.plans.preview(identity, project_id, revision_id, request)
        if preview.plan is None:
            raise BackendError(preview.code, "No executable plan is available for this revision")
        self.plans.require_mesh_available(identity, project_id, preview.plan)
        scope = self.authorization.revalidate(identity, project_id, "analysis:submit")[1]
        self.authorization.revalidate(identity, project_id, "model:read")
        with self.work(scope) as uow:
            job = uow.jobs.submit(
                preview.plan, identity, key_hash, request_hash, options, self.policy
            )
            uow.commit()
        return job

    def get(self, identity: AuthenticatedIdentity, project_id: UUID, job_id: UUID) -> AnalysisJob:
        scope = self.authorization.require(identity, project_id, "results:read")[1]
        with self.work(scope) as uow:
            return uow.jobs.get(job_id)

    def plan(self, identity: AuthenticatedIdentity, project_id: UUID, job_id: UUID) -> AnalysisPlan:
        scope = self.authorization.require(identity, project_id, "model:read")[1]
        with self.work(scope) as uow:
            return uow.jobs.plan(job_id)

    def events(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        job_id: UUID,
        *,
        after: int = 0,
        limit: int = 100,
    ) -> tuple[JobEvent, ...]:
        scope = self.authorization.revalidate(identity, project_id, "results:read")[1]
        with self.work(scope) as uow:
            return uow.jobs.events(job_id, after, limit)

    def cancel(
        self, identity: AuthenticatedIdentity, project_id: UUID, job_id: UUID
    ) -> AnalysisJob:
        scope = self.authorization.require(identity, project_id, "model:read")[1]
        with self.work(scope) as uow:
            owner = uow.jobs.get(job_id).created_by
        scope = self.authorization.require(
            identity, project_id, "analysis:cancel", resource_owner_id=owner
        )[1]
        with self.work(scope) as uow:
            job = uow.jobs.cancel(job_id)
            uow.commit()
        return job

    def check_execution(self, authorization: ExecutionAuthorization) -> None:
        """Retain captured credential/binding/expiry and recheck execution parents."""
        identity, project = authorization.identity, authorization.project_id
        scope = self.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.authorization.revalidate(identity, project, "model:read")
        with self.work(scope) as uow:
            revision = uow.revisions.get(scope, authorization.revision_id)
            if authorization.source_result_id is not None:
                self.authorization.revalidate(identity, project, "results:read")
                uow.results.get(authorization.source_result_id)
        if revision.content_hash != authorization.revision_hash:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen revision content differs")
