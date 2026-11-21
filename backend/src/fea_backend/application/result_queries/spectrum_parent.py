"""Resolve a published modal parent into data-only spectrum child inputs.

No FE assembly/solve here. The numerical child must still independently verify
the returned frozen/raw dependency. This is not a second execution API.
"""

from uuid import UUID

from pydantic import ValidationError

from fea_backend.application.analysis_plans.planner import plan_hash
from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.contracts import AnalysisPlan, RawResult
from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.modal import ModalRawResult
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.domain.spectrum import FrozenSpectrumInput
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery
from fea_backend.errors import BackendError

MAX_MODAL_PARENT_BYTES = 16_777_216


def checked_parent_raw(
    parent: PublishedModalResult, plan: AnalysisPlan, data: bytes
) -> ModalRawResult:
    """Check persisted lineage and checked raw identities, without replacing modes."""
    if len(data) > MAX_MODAL_PARENT_BYTES:
        raise BackendError("SPECTRUM_DEPENDENCY_TOO_LARGE", "Modal parent exceeds handoff budget")
    try:
        raw = RawResult.model_validate_json(data)
    except ValidationError as exc:
        raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Invalid modal raw artifact") from exc
    meta, execution = parent.header.normalization, plan.execution
    if (
        execution is None
        or plan_hash(plan) != plan.plan_hash
        or execution.modal is None
        or plan.request.kind != "modal"
        or (plan.plan_id, plan.revision_id, plan.plan_hash, plan.revision_hash)
        != (parent.plan_id, parent.revision_id, meta.plan_hash, meta.revision_hash)
        or raw.attempt_id != parent.attempt_id
        or raw.fields
        or raw.modal_data is None
        or any(
            value is not None
            for key, value in raw.model_dump().items()
            if key.endswith("_data") and key != "modal_data"
        )
        or len(data) != parent.raw_artifact.byte_length
        or digest(data) != parent.raw_artifact.checksum
        or digest(data) != parent.manifest.raw_checksum
    ):
        raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Modal parent plan/raw lineage differs")
    modal = raw.modal_data
    frozen = execution.modal
    if (
        contract_hash(frozen) != modal.input_hash
        or modal.input_hash != meta.quality.input_hash
        or contract_hash(modal) != meta.quality.raw_hash
        or modal.result.dependency_hash != frozen.modal_dependency_hash
        or modal.result.runtime_source_hash != meta.implementation_hash
        or frozen.runtime_source_hash != meta.implementation_hash
        or execution.compiled_hash != meta.compiled_hash
        or execution.mesh != meta.mesh
    ):
        raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Modal raw verification identity differs")
    return modal


def load_spectrum_parent(
    queries: ModalQueries,
    identity: AuthenticatedIdentity,
    project: UUID,
    result: UUID,
    query: SpectrumDependencyQuery,
) -> tuple[FrozenSpectrumInput, ModalRawResult]:
    """Fresh authorization before/after bounded I/O; no credentials enter the handoff."""
    queries.results.authorization.revalidate(identity, project, "analysis:submit")
    review = queries.spectrum_dependency(identity, project, result, query)
    parent = queries.get(identity, project, result)
    reference = parent.raw_artifact
    if not 0 < reference.byte_length <= MAX_MODAL_PARENT_BYTES:
        raise BackendError("SPECTRUM_DEPENDENCY_TOO_LARGE", "Modal parent exceeds handoff budget")
    service = queries.results
    scope = service.authorization.revalidate(identity, project, "model:read")[1]
    with service.work(scope) as uow:
        plan = uow.plans.record(parent.plan_id).plan
    payload = bytearray()
    with queries.artifacts.open_range(identity, project, reference.artifact_id) as (
        descriptor,
        chunks,
    ):
        if (
            descriptor.artifact_id,
            descriptor.checksum,
            descriptor.byte_length,
            descriptor.media_type,
        ) != (
            reference.artifact_id,
            reference.checksum,
            reference.byte_length,
            reference.media_type,
        ):
            raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Raw artifact metadata differs")
        for chunk in chunks:
            if len(payload) + len(chunk) > reference.byte_length:
                raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Raw artifact length differs")
            payload.extend(chunk)
    modal = checked_parent_raw(parent, plan, bytes(payload))
    queries.artifacts.reauthorize(identity, project, reference.artifact_id)
    current = queries.spectrum_dependency(identity, project, result, query)
    if current != review:
        raise BackendError("SPECTRUM_DEPENDENCY_INVALID", "Modal parent changed during read")
    assert plan.execution is not None and plan.execution.modal is not None
    return FrozenSpectrumInput(
        modal=plan.execution.modal, modal_raw_hash=contract_hash(modal), settings=query.settings
    ), modal
