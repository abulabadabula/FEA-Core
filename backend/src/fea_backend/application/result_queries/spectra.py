"""Authorized durable spectrum submission and bounded receipt reads; no HTTP solve."""

import json
import re
from uuid import UUID

from pydantic import ValidationError

from fea_backend.application.jobs.service import JobService
from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.jobs import JobOptions
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.domain.spectrum import VerifiedSpectrumResult
from fea_backend.domain.spectrum_exchange import SpectrumExportMetadata, exchange_prefix
from fea_backend.domain.spectrum_queries import (
    SpectrumPeakPage,
    SpectrumPeakQuery,
    SpectrumPeakRow,
    SpectrumStatus,
    SpectrumSubmission,
)
from fea_backend.domain.spectrum_task import FrozenSpectrumTask
from fea_backend.errors import BackendError


class SpectrumService:
    def __init__(self, jobs: JobService, modal: ModalQueries):
        self.jobs, self.modal = jobs, modal

    def submit(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        result: UUID,
        body: SpectrumSubmission,
        key: str,
    ) -> SpectrumStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        parent = self.modal.get(identity, project, result)
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", key) is None:
            raise BackendError("IDEMPOTENCY_KEY_INVALID", "Opaque idempotency key required")
        task = FrozenSpectrumTask(
            source_result_id=result,
            source_manifest_checksum=parent.manifest_artifact.checksum,
            source_raw_checksum=parent.raw_artifact.checksum,
            query=body.query,
            wall_time_seconds=body.wall_time_seconds,
            memory_mib=body.memory_mib,
        )
        key_hash = digest(("spectrum:" + key).encode())
        request_hash = digest(
            json.dumps(
                {"task": task.model_dump(mode="json"), "review": body.expected_review_hash},
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        )
        with self.jobs.work(scope) as uow:
            existing = uow.jobs.idempotent(key_hash, request_hash)
        if existing is not None:
            return self.status(identity, project, existing.job_id)
        review = self.modal.spectrum_dependency(identity, project, result, body.query)
        if review.review_hash != body.expected_review_hash:
            raise BackendError(
                "SPECTRUM_REVIEW_CONFLICT", "Review spectrum settings and dependency again"
            )
        limits = self.jobs.plans.limits(scope.tenant_id)
        if body.wall_time_seconds > limits.wall_time_seconds or body.memory_mib > limits.memory_mib:
            raise BackendError("PLAN_LIMITS_CHANGED", "Spectrum resources exceed current limits")
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        self.modal.verify_reference(identity, project, result, body.query.modal)
        with self.jobs.work(scope) as uow:
            plan = uow.plans.get(scope, parent.plan_id)
            job = uow.jobs.submit(
                plan,
                identity,
                key_hash,
                request_hash,
                JobOptions(max_attempts=1),
                self.jobs.policy,
                spectrum=task,
            )
            uow.commit()
        return self.status(identity, project, job.job_id)

    def status(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> SpectrumStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "results:read")[1]
        with self.jobs.work(scope) as uow:
            value = uow.jobs.spectrum_status(job)
        parent = self.modal.get(identity, project, value.source.source_result_id)
        if (
            parent.manifest_artifact.checksum != value.source.source_manifest_checksum
            or parent.raw_artifact.checksum != value.source.source_raw_checksum
        ):
            raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Spectrum parent differs")
        return value

    def peaks(
        self, identity: AuthenticatedIdentity, project: UUID, job: UUID, query: SpectrumPeakQuery
    ) -> SpectrumPeakPage:
        status = self.status(identity, project, job)
        if status.job.state != "succeeded" or status.output is None:
            raise BackendError("SPECTRUM_RESULT_NOT_READY", "Spectrum has no published result")
        ref = status.output.artifact
        if not 0 < ref.byte_length <= 67108864:
            raise BackendError("SPECTRUM_OUTPUT_INVALID", "Spectrum receipt exceeds read budget")
        data = bytearray()
        with self.modal.artifacts.open_range(identity, project, ref.artifact_id) as (
            descriptor,
            chunks,
        ):
            if descriptor.reference() != ref:
                raise BackendError("SPECTRUM_OUTPUT_INVALID", "Spectrum artifact metadata differs")
            for chunk in chunks:
                if len(data) + len(chunk) > ref.byte_length:
                    raise BackendError("SPECTRUM_OUTPUT_INVALID", "Spectrum receipt length differs")
                data.extend(chunk)
        if len(data) != ref.byte_length or digest(bytes(data)) != ref.checksum:
            raise BackendError("SPECTRUM_OUTPUT_INVALID", "Spectrum receipt checksum differs")
        try:
            value = VerifiedSpectrumResult.model_validate_json(data)
        except ValidationError as exc:
            raise BackendError("SPECTRUM_OUTPUT_INVALID", "Invalid spectrum receipt") from exc
        if (
            value.raw.input_hash != status.output.input_hash
            or value.raw.modal_raw_hash != status.output.modal_raw_hash
            or value.frozen.settings != status.source.query.settings
            or contract_hash(value.frozen.modal) != status.source.query.modal.input_hash
        ):
            raise BackendError("SPECTRUM_OUTPUT_INVALID", "Spectrum receipt binding differs")
        result = value.raw.result
        if query.offset > len(result.channels):
            raise BackendError("QUERY_INVALID", "Invalid peak offset")
        end = min(query.offset + query.limit, len(result.channels))
        reply = SpectrumPeakPage(
            job_id=job,
            source_result_id=status.source.source_result_id,
            settings=result.settings,
            direction_mass_ratios=tuple(d.mass_ratio for d in result.directions),
            artifact_checksum=ref.checksum,
            warnings=result.warnings,
            rows=tuple(
                SpectrumPeakRow(
                    index=i,
                    channel=result.channels[i],
                    peak=result.peaks[i],
                    directional_peaks=tuple(d.peaks[i] for d in result.directions),
                )
                for i in range(query.offset, end)
            ),
            next_offset=end if end < len(result.channels) else None,
        )
        if len(reply.model_dump_json().encode()) > 1048576:
            raise BackendError("QUERY_TOO_LARGE", "Spectrum peak page exceeds response budget")
        self.modal.artifacts.reauthorize(identity, project, ref.artifact_id)
        self.status(identity, project, job)
        return reply

    def export_metadata(
        self, identity: AuthenticatedIdentity, project: UUID, job: UUID
    ) -> SpectrumExportMetadata:
        status = self.status(identity, project, job)
        if status.job.state != "succeeded" or status.output is None:
            raise BackendError("SPECTRUM_RESULT_NOT_READY", "Spectrum has no published result")
        descriptor = self.modal.artifacts.head(
            identity, project, status.output.artifact.artifact_id
        )
        if descriptor.reference() != status.output.artifact:
            raise BackendError("SPECTRUM_OUTPUT_INVALID", "Spectrum artifact metadata differs")
        try:
            metadata = SpectrumExportMetadata(source=status)
            exchange_prefix(metadata)
        except ValueError as exc:
            raise BackendError("SPECTRUM_OUTPUT_INVALID", "Spectrum export exceeds limits") from exc
        return metadata
