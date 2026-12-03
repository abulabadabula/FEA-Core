"""Authorized bounded modal metadata and float64 shape pages."""

import io
import json
from uuid import UUID

import numpy as np

from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.results import ResultService
from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.modal import (
    ModalContext,
    ModalContributionPage,
    ModalContributionQuery,
    ModalContributionRow,
    ModalMassContext,
    ModalOverview,
    ModalReferenceQuery,
    ModalShapePage,
    ModalShapeQuery,
    ModalShapeRow,
)
from fea_backend.domain.modal_geometry import ModalGeometryOverview
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery, SpectrumDependencyReview
from fea_backend.errors import BackendError


def modal_overview(value: PublishedModalResult) -> ModalOverview:
    overview = ModalOverview(
        timings_ms=value.measurements.timings_ms,
        queue_timing=value.measurements.queue_timing,
        output_transfers=value.measurements.output_transfers,
        result_id=value.result_id,
        job_id=value.job_id,
        revision_id=value.revision_id,
        plan_id=value.plan_id,
        attempt_id=value.attempt_id,
        created_at=value.created_at,
        provenance=value.header.normalization,
    )
    if len(overview.model_dump_json().encode()) > 1048576:
        raise BackendError("QUERY_TOO_LARGE", "Modal summary exceeds response budget")
    return overview


class ModalQueries:
    def spectrum_dependency(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        result: UUID,
        query: "SpectrumDependencyQuery",
    ) -> "SpectrumDependencyReview":
        from fea_backend.application.result_queries.spectrum_dependency import review_settings
        from fea_backend.domain.serialization import digest

        context = self.verify_reference(identity, project, result, query.modal)
        warnings = review_settings(context, query)
        value = self.get(identity, project, result)
        # Bind the actual persisted raw parent, not a caller-supplied artifact label.
        reply = SpectrumDependencyReview(
            context=context,
            settings=query.settings,
            raw_artifact_id=value.raw_artifact.artifact_id,
            raw_checksum=value.raw_artifact.checksum,
            review_hash=digest(
                json.dumps(
                    {
                        "query": query.model_dump(mode="json"),
                        "context": context.model_dump(mode="json"),
                        "raw_artifact": value.raw_artifact.model_dump(mode="json"),
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode()
            ),
            warnings=warnings,
        )
        if len(reply.model_dump_json().encode()) > 1048576:
            raise BackendError("QUERY_TOO_LARGE", "Spectrum dependency review exceeds budget")
        # A reference/review is not a capability token; reauthorize before return.
        self.verify_reference(identity, project, result, query.modal)
        return reply

    def __init__(self, results: ResultService, artifacts: ArtifactService):
        self.results, self.artifacts = results, artifacts

    def get(
        self, identity: AuthenticatedIdentity, project: UUID, result: UUID
    ) -> PublishedModalResult:
        value = self.results.get_any(identity, project, result)
        if not isinstance(value, PublishedModalResult):
            raise BackendError(
                "RESULT_ANALYSIS_UNSUPPORTED", "A published modal result is required"
            )
        return value

    def summary(
        self, identity: AuthenticatedIdentity, project: UUID, result: UUID
    ) -> ModalOverview:
        value = self.get(identity, project, result)
        return modal_overview(value)

    def _context(self, value: PublishedModalResult) -> ModalContext:
        evidence = value.header.mass_evidence
        return ModalContext(
            result_id=value.result_id,
            job_id=value.job_id,
            revision_id=value.revision_id,
            plan_id=value.plan_id,
            attempt_id=value.attempt_id,
            created_at=value.created_at,
            provenance=value.header.normalization,
            mass=ModalMassContext(
                input_hash=evidence.input_hash,
                mass_hash=evidence.mass_hash,
                dependency_hash=evidence.dependency_hash,
                coverage=evidence.coverage,
                contribution_count=len(evidence.contributions),
            )
            if evidence
            else None,
        )

    def context(self, identity: AuthenticatedIdentity, project: UUID, result: UUID) -> ModalContext:
        reply = self._context(self.get(identity, project, result))
        if len(reply.model_dump_json().encode()) > 1048576:
            raise BackendError("QUERY_TOO_LARGE", "Modal context exceeds response budget")
        self.get(identity, project, result)
        return reply

    def verify_reference(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        result: UUID,
        query: ModalReferenceQuery,
    ) -> ModalContext:
        from fea_backend.solvers.native.advanced3d.common import source_hash

        value = self.get(identity, project, result)
        evidence, meta = value.header.mass_evidence, value.header.normalization
        if evidence is None:
            raise BackendError(
                "MODAL_CONTEXT_UNAVAILABLE", "Legacy result has no frozen modal reference"
            )
        if (
            query.revision_id != value.revision_id
            or query.input != evidence.input
            or query.input_hash != evidence.input_hash
            or query.mass_hash != evidence.mass_hash
            or query.dependency_hash != evidence.dependency_hash
            or query.compiled_hash != meta.compiled_hash
            or query.mesh_hash != (meta.mesh.mesh_hash if meta.mesh else None)
            or query.implementation_hash != meta.implementation_hash
            or source_hash() != meta.implementation_hash
        ):
            raise BackendError(
                "MODAL_REFERENCE_MISMATCH",
                "Modal reference does not match target revision, parameters "
                "or current implementation",
            )
        return self.context(identity, project, result)

    def contributions(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        result: UUID,
        query: ModalContributionQuery,
    ) -> ModalContributionPage:
        value = self.get(identity, project, result)
        evidence = value.header.mass_evidence
        if evidence is None:
            raise BackendError(
                "MODAL_CONTEXT_UNAVAILABLE", "This legacy result has no stored mass trace"
            )
        if query.offset > len(evidence.contributions):
            raise BackendError("QUERY_INVALID", "Invalid contribution offset")
        parents = (
            {e.input_id: e.source_id for e in value.header.geometry.elements}
            if value.header.geometry
            else {}
        )
        end = min(query.offset + query.limit, len(evidence.contributions))
        reply = ModalContributionPage(
            context=self._context(value),
            rows=tuple(
                ModalContributionRow(
                    index=i,
                    **row.model_dump(),
                    original_source_id=parents.get(row.target_id, parents.get(row.source_id)),
                )
                for i in range(query.offset, end)
                for row in (evidence.contributions[i],)
            ),
            next_offset=end if end < len(evidence.contributions) else None,
        )
        if len(reply.model_dump_json().encode()) > 1048576:
            raise BackendError("QUERY_TOO_LARGE", "Modal contributions exceed response budget")
        self.get(identity, project, result)
        return reply

    def geometry(
        self, identity: AuthenticatedIdentity, project: UUID, result: UUID
    ) -> ModalGeometryOverview:
        value = self.get(identity, project, result)
        meta, geometry = value.header.normalization, value.header.geometry
        reply = ModalGeometryOverview(
            result_id=result,
            job_id=value.job_id,
            revision_id=value.revision_id,
            plan_id=value.plan_id,
            attempt_id=value.attempt_id,
            revision_hash=meta.revision_hash,
            plan_hash=meta.plan_hash,
            compiled_hash=meta.compiled_hash,
            implementation_hash=meta.implementation_hash,
            raw_checksum=meta.raw_checksum,
            mesh_hash=meta.mesh.mesh_hash if meta.mesh else None,
            geometry=geometry,
            geometry_hash=value.header.geometry_checksum,
        )
        if len(reply.model_dump_json().encode()) > 1048576:
            raise BackendError("QUERY_TOO_LARGE", "Modal geometry exceeds response budget")
        self.get(identity, project, result)
        return reply

    def shapes(
        self, identity: AuthenticatedIdentity, project: UUID, result: UUID, query: ModalShapeQuery
    ) -> ModalShapePage:
        value = self.get(identity, project, result)
        header = value.header
        mode = next(
            (
                i
                for i, m in enumerate(header.normalization.summary.modes)
                if m.mode_id == query.mode_id
            ),
            None,
        )
        if mode is None or query.offset > len(header.dofs):
            raise BackendError("QUERY_INVALID", "Unknown mode or shape offset")
        prefix = self.artifacts.read_result_range(
            identity,
            project,
            value.fields_artifact,
            offset=0,
            length=header.shape_data_offset,
            checksum=header.shape_header_checksum,
        )
        stream = io.BytesIO(prefix)
        try:
            version = np.lib.format.read_magic(stream)
            if version != (1, 0):
                raise ValueError("Unsupported modal npy version")
            shape, fortran, dtype = np.lib.format.read_array_header_1_0(
                stream, max_header_size=4096
            )
            if (
                shape != (len(header.mode_checksums), len(header.dofs))
                or fortran
                or dtype != np.dtype("<f8")
                or stream.tell() != len(prefix)
            ):
                raise ValueError("Modal npy directory mismatch")
        except (ValueError, EOFError):
            raise BackendError("ARTIFACT_CORRUPT", "Invalid modal shape header") from None
        length = len(header.dofs) * 8
        data = self.artifacts.read_result_range(
            identity,
            project,
            value.fields_artifact,
            offset=header.shape_data_offset + mode * length,
            length=length,
            checksum=header.mode_checksums[mode],
        )
        amplitudes = np.frombuffer(data, dtype="<f8")
        if not np.isfinite(amplitudes).all():
            raise BackendError("ARTIFACT_CORRUPT", "Nonfinite modal shape data")
        end = min(query.offset + query.limit, len(header.dofs))
        page = ModalShapePage(
            result_id=result,
            mode_id=query.mode_id,
            provenance=header.normalization,
            rows=tuple(
                ModalShapeRow(
                    index=i, amplitude=float(amplitudes[i]), **header.dofs[i].model_dump()
                )
                for i in range(query.offset, end)
            ),
            next_offset=end if end < len(header.dofs) else None,
        )
        self.get(identity, project, result)
        if len(page.model_dump_json().encode()) > 1048576:
            raise BackendError("QUERY_TOO_LARGE", "Modal page exceeds response budget")
        return page
