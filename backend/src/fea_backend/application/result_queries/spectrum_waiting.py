"""Admit a resource-reserved spectrum dependency without inventing a modal result."""

import re
from uuid import UUID

from fea_backend.application.result_queries.spectra import SpectrumService
from fea_backend.domain.jobs import JobOptions
from fea_backend.domain.modal import ModalReferenceQuery
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery
from fea_backend.domain.spectrum_waiting import (
    FrozenSpectrumDependency,
    SpectrumWaitingStatus,
    SpectrumWaitingSubmission,
)
from fea_backend.errors import BackendError


class SpectrumWaiting:
    def __init__(self, spectra: SpectrumService):
        self.spectra, self.jobs = spectra, spectra.jobs

    def submit(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        parent_id: UUID,
        body: SpectrumWaitingSubmission,
        key: str,
    ) -> SpectrumWaitingStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        self.jobs.authorization.revalidate(identity, project, "results:read")
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", key) is None:
            raise BackendError("IDEMPOTENCY_KEY_INVALID", "Opaque idempotency key required")
        with self.jobs.work(scope) as uow:
            parent = uow.jobs.get(parent_id)
            plan = uow.jobs.plan(parent_id)
        frozen = plan.execution.modal if plan.execution else None
        if parent.kind != "analysis" or frozen is None or plan.request.kind != "modal":
            raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "A frozen modal job is required")
        if body.expected_plan_hash != parent.plan_hash:
            raise BackendError("SPECTRUM_REVIEW_CONFLICT", "Review the selected modal plan")
        task = FrozenSpectrumDependency(
            source_job_id=parent_id,
            source_plan_hash=parent.plan_hash,
            wall_time_seconds=body.wall_time_seconds,
            memory_mib=body.memory_mib,
            query=SpectrumDependencyQuery(
                settings=body.settings,
                modal=ModalReferenceQuery(
                    revision_id=parent.revision_id,
                    input=frozen.analysis,
                    input_hash=contract_hash(frozen),
                    mass_hash=frozen.mass_hash,
                    dependency_hash=frozen.modal_dependency_hash,
                    compiled_hash=frozen.compiled_hash,
                    mesh_hash=plan.execution.mesh.mesh_hash
                    if plan.execution and plan.execution.mesh
                    else None,
                    implementation_hash=frozen.runtime_source_hash,
                ),
            ),
        )
        key_hash, request_hash = digest(("spectrum-wait:" + key).encode()), contract_hash(task)
        with self.jobs.work(scope) as uow:
            existing = uow.jobs.idempotent(key_hash, request_hash)
        if existing is not None:
            return self.status(identity, project, existing.job_id)
        if parent.state in {"failed", "cancelled", "cancel_requested"}:
            raise BackendError(
                "SPECTRUM_DEPENDENCY_FAILED", "The selected modal job cannot succeed"
            )
        limits = self.jobs.plans.limits(scope.tenant_id)
        if body.wall_time_seconds > limits.wall_time_seconds or body.memory_mib > limits.memory_mib:
            raise BackendError("PLAN_LIMITS_CHANGED", "Spectrum resources exceed current limits")
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        with self.jobs.work(scope) as uow:
            value = uow.jobs.submit(
                plan,
                identity,
                key_hash,
                request_hash,
                JobOptions(max_attempts=1),
                self.jobs.policy,
                dependency=task,
            )
            uow.commit()
        return self.status(identity, project, value.job_id)

    def status(
        self, identity: AuthenticatedIdentity, project: UUID, job: UUID
    ) -> SpectrumWaitingStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "results:read")[1]
        with self.jobs.work(scope) as uow:
            value = uow.jobs.spectrum_waiting_status(job)
            parent = uow.jobs.get(value.dependency.source_job_id)
        if parent.plan_hash != value.dependency.source_plan_hash:
            raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Frozen modal parent differs")
        if value.resolved is not None:
            self.spectra.status(identity, project, job)
        return value
