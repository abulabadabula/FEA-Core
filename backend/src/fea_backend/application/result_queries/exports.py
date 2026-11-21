"""Submission and bounded status reads; exports never run in an HTTP handler."""

import json
import re
from uuid import UUID

from fea_backend.application.jobs.results import ResultService
from fea_backend.application.jobs.service import JobService
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.exports import ExportStatus, FrozenExport
from fea_backend.domain.jobs import JobOptions
from fea_backend.domain.queries import ExportRequest
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError


class ResultExports:
    def __init__(self, jobs: JobService, results: ResultService) -> None:
        self.jobs, self.results = jobs, results

    def submit(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        result_id: UUID,
        request: ExportRequest,
        key: str,
    ) -> ExportStatus:
        result = self.results.get_any(identity, project_id, result_id)
        if not isinstance(result, PublishedResult):
            raise BackendError(
                "EXPORT_ANALYSIS_UNSUPPORTED",
                "Modal shapes require their typed query; static exchange is unsupported",
            )
        scope = self.jobs.authorization.revalidate(identity, project_id, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project_id, "model:read")
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", key) is None:
            raise BackendError(
                "IDEMPOTENCY_KEY_INVALID", "An 8–128 character opaque key is required"
            )
        mesh = result.header.normalization.mesh
        if request.query.mesh_hash is not None and (
            mesh is None or mesh.mesh_hash != request.query.mesh_hash
        ):
            raise BackendError("QUERY_MESH_INVALID", "Export mesh differs from frozen result")
        frozen = FrozenExport(
            source_result_id=result_id,
            source_manifest_checksum=result.manifest_artifact.checksum,
            request=request,
        )
        # Namespace the operation. An analysis key cannot alias an export submission.
        key_hash = digest(("result-export:" + key).encode())
        request_hash = digest(
            json.dumps(
                frozen.model_dump(mode="json"),
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        )
        with self.jobs.work(scope) as uow:
            existing = uow.jobs.idempotent(key_hash, request_hash)
            if existing is None:
                plan = uow.plans.get(scope, result.plan_id)
                if plan.request.kind != "linear_static":
                    raise BackendError(
                        "EXPORT_ANALYSIS_UNSUPPORTED", "Only static exchange is supported"
                    )
                existing = uow.jobs.submit(
                    plan,
                    identity,
                    key_hash,
                    request_hash,
                    JobOptions(resource_class="batch", max_attempts=1),
                    self.jobs.policy,
                    export=frozen,
                )
                uow.commit()
        return self.status(identity, project_id, existing.job_id)

    def status(
        self, identity: AuthenticatedIdentity, project_id: UUID, job_id: UUID
    ) -> ExportStatus:
        scope = self.jobs.authorization.revalidate(identity, project_id, "results:read")[1]
        with self.jobs.work(scope) as uow:
            value = uow.jobs.export_status(job_id)
        result = self.results.get(identity, project_id, value.source.source_result_id)
        if result.manifest_artifact.checksum != value.source.source_manifest_checksum:
            raise BackendError("RESULT_INTEGRITY_INVALID", "Export source changed")
        return value
