"""Authorized history eligibility and bounded persisted modal reads; no numerical solve."""

import json
from uuid import UUID

from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.application.result_queries.spectrum_parent import MAX_MODAL_PARENT_BYTES, checked_parent_raw
from fea_backend.domain.history_task import HistoryDependencyQuery, HistoryReview
from fea_backend.domain.modal import FrozenModalInput, ModalRawResult
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError


def review_history(
    queries: ModalQueries, identity: AuthenticatedIdentity, project: UUID,
    result: UUID, query: HistoryDependencyQuery,
) -> HistoryReview:
    query = HistoryDependencyQuery.model_validate(query.model_dump(mode="json"))
    queries.results.authorization.revalidate(identity, project, "analysis:submit")
    queries.results.authorization.revalidate(identity, project, "model:read")
    context = queries.verify_reference(identity, project, result, query.modal)
    parent = queries.get(identity, project, result)
    settings = query.settings
    times = settings.grid.steps + 1
    physical = len(parent.header.dofs)
    if times * (settings.modal.modes + 3 * physical) > 2000000:
        raise BackendError("HISTORY_RESOURCE_LIMIT", "Time/DOF history budget exceeded")
    if not 0 < parent.raw_artifact.byte_length <= MAX_MODAL_PARENT_BYTES:
        raise BackendError("HISTORY_DEPENDENCY_TOO_LARGE", "Modal parent exceeds handoff budget")
    ratios = {row.direction: row.accessible_ratio for row in context.provenance.summary.direction_mass}
    warnings = []
    for excitation in settings.grid.excitations:
        ratio = ratios[excitation.direction]
        if ratio is None:
            raise BackendError("HISTORY_NO_ACCESSIBLE_MASS", "Excitation has no accessible mass")
        if ratio + 1e-10 < settings.minimum_mass_ratio:
            if settings.insufficient_mass == "reject":
                raise BackendError("HISTORY_MASS_COVERAGE", "Insufficient captured modal mass")
            warnings.append(f"{excitation.direction}: insufficient captured/accessible mass")
        if excitation.extrapolation == "reject" and (
            excitation.function.points[0][0] > 0
            or excitation.function.points[-1][0] < settings.grid.dt * settings.grid.steps
        ):
            raise BackendError("HISTORY_TIME_RANGE", "Grid extends outside excitation record")
    # Hash the full immutable parent and parameters; this is a review, not authority.
    return HistoryReview(
        context=context, query=query,
        source_manifest_checksum=parent.manifest_artifact.checksum,
        source_raw_checksum=parent.raw_artifact.checksum,
        review_hash=digest(json.dumps(dict(
            context=context.model_dump(mode="json"), query=query.model_dump(mode="json"),
            manifest=parent.manifest_artifact.checksum, raw=parent.raw_artifact.checksum,
        ), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()), warnings=tuple(warnings),
    )


def load_history_parent(
    queries: ModalQueries, identity: AuthenticatedIdentity, project: UUID,
    result: UUID, query: HistoryDependencyQuery,
) -> tuple[FrozenModalInput, ModalRawResult]:
    before = review_history(queries, identity, project, result, query)
    parent = queries.get(identity, project, result)
    scope = queries.results.authorization.revalidate(identity, project, "model:read")[1]
    with queries.results.work(scope) as uow:
        plan = uow.plans.record(parent.plan_id).plan
    reference = parent.raw_artifact
    payload = bytearray()
    with queries.artifacts.open_range(identity, project, reference.artifact_id) as (descriptor, chunks):
        if descriptor.reference() != reference:
            raise BackendError("HISTORY_DEPENDENCY_INVALID", "Modal raw descriptor differs")
        for chunk in chunks:
            if len(payload) + len(chunk) > reference.byte_length:
                raise BackendError("HISTORY_DEPENDENCY_INVALID", "Modal raw length differs")
            payload.extend(chunk)
    raw = checked_parent_raw(parent, plan, bytes(payload))
    queries.artifacts.reauthorize(identity, project, reference.artifact_id)
    if review_history(queries, identity, project, result, query) != before:
        raise BackendError("HISTORY_DEPENDENCY_INVALID", "Modal dependency changed during read")
    assert plan.execution is not None and plan.execution.modal is not None
    return plan.execution.modal, raw
