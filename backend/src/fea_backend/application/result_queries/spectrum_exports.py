"""Durable spectrum CSV admission/status; conversion never runs in HTTP."""

import re
from uuid import UUID

from fea_backend.application.result_queries.spectra import SpectrumService
from fea_backend.domain.jobs import JobOptions
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.domain.spectrum_exports import (
    FrozenSpectrumExport,
    SpectrumCSVRequest,
    SpectrumExportStatus,
)
from fea_backend.errors import BackendError


class SpectrumExports:
    def __init__(self, spectra: SpectrumService):
        self.spectra, self.jobs = spectra, spectra.jobs

    def submit(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        source: UUID,
        request: SpectrumCSVRequest,
        key: str,
    ) -> SpectrumExportStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        metadata = self.spectra.export_metadata(identity, project, source)
        output = metadata.source.output
        assert output is not None
        if request.expected_receipt_checksum != output.artifact.checksum:
            raise BackendError("SPECTRUM_EXPORT_CONFLICT", "Review the published spectrum source")
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", key) is None:
            raise BackendError("IDEMPOTENCY_KEY_INVALID", "Opaque idempotency key required")
        task = FrozenSpectrumExport(
            source_job_id=source,
            source_result_id=metadata.source.source.source_result_id,
            source_manifest_checksum=metadata.source.source.source_manifest_checksum,
            request=request,
            source=metadata,
        )
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        with self.jobs.work(scope) as uow:
            existing = uow.jobs.idempotent(
                digest(("spectrum-export:" + key).encode()), contract_hash(task)
            )
            if existing is None:
                plan = uow.plans.get(scope, metadata.source.job.plan_id)
                existing = uow.jobs.submit(
                    plan,
                    identity,
                    digest(("spectrum-export:" + key).encode()),
                    contract_hash(task),
                    JobOptions(resource_class="batch", max_attempts=1),
                    self.jobs.policy,
                    spectrum_export=task,
                )
                uow.commit()
        return self.status(identity, project, existing.job_id)

    def status(
        self, identity: AuthenticatedIdentity, project: UUID, job: UUID
    ) -> SpectrumExportStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "results:read")[1]
        with self.jobs.work(scope) as uow:
            value = uow.jobs.spectrum_export_status(job)
        current = self.spectra.export_metadata(identity, project, value.source.source_job_id)
        if current != value.source.source:
            raise BackendError("SPECTRUM_EXPORT_CONFLICT", "Frozen spectrum export source differs")
        return value
