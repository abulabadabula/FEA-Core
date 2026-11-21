"""Frozen model/plan + portable raw -> normalized fields, quality, manifest and small summary."""

import json

import numpy as np
from pydantic import ValidationError

from fea_backend.domain.contracts import (
    AnalysisModel,
    AnalysisPlan,
    RawResult,
    ResultBundle,
    ResultField,
    ResultManifest,
)
from fea_backend.domain.models import Issue
from fea_backend.domain.results import NormalizationMetadata, ResultSummary
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.combinations import add_cases, envelopes, summary_extrema
from fea_backend.postprocessing.inputs import member_views, pattern_factors
from fea_backend.postprocessing.member_rows import append_member_rows
from fea_backend.postprocessing.quality import CaseVectors, check_quality
from fea_backend.postprocessing.version import VERSION, implementation_hash


def checksum(value: object) -> str:
    return digest(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    )


def _normalize(
    raw: RawResult,
    manifest: ResultManifest,
    *,
    model: AnalysisModel | None = None,
    plan: AnalysisPlan | None = None,
) -> ResultBundle:
    if (
        model is None
        or plan is None
        or plan.execution is None
        or plan.execution.settings.postprocessing is None
    ):
        raise BackendError(
            "POSTPROCESSOR_CONTEXT_REQUIRED", "Frozen model/plan and postprocessing policy required"
        )
    from fea_backend.application.analysis_plans.planner import require_frozen_model

    require_frozen_model(plan, model)
    try:
        raw = RawResult.model_validate_json(raw.model_dump_json())
    except (ValidationError, ValueError) as exc:
        raise BackendError("RESULT_INPUT_INVALID", "Invalid or non-finite raw result") from exc
    if (
        sum(
            v is not None
            for v in (
                raw.native_data,
                raw.spatial_data,
                raw.shell_data,
                raw.plane_data,
                raw.equal_data,
                raw.diaphragm_data,
                raw.body_data,
            )
        )
        != 1
    ):
        raise BackendError("RESULT_INPUT_INVALID", "Exactly one portable raw payload required")
    if raw.shell_data is not None:
        from fea_backend.postprocessing.shell_bundle import normalize_shell

        return normalize_shell(raw, manifest, model, plan)
    if raw.body_data is not None:
        from fea_backend.postprocessing.body_bundle import normalize_body

        return normalize_body(raw, manifest, model, plan)
    if raw.diaphragm_data is not None:
        from fea_backend.postprocessing.diaphragm_bundle import normalize_diaphragm

        return normalize_diaphragm(raw, manifest, model, plan)
    if raw.equal_data is not None:
        from fea_backend.postprocessing.equal_bundle import normalize_equal

        return normalize_equal(raw, manifest, model, plan)
    if raw.plane_data is not None:
        from fea_backend.postprocessing.plane_bundle import normalize_plane

        return normalize_plane(raw, manifest, model, plan)
    data = raw.native_data or raw.spatial_data
    assert data is not None
    if (
        (
            manifest.revision_id,
            manifest.plan_id,
            manifest.attempt_id,
            manifest.engine,
            manifest.engine_version,
            manifest.adapter_version,
        )
        != (
            model.revision_id,
            plan.plan_id,
            raw.attempt_id,
            plan.solver.engine,
            plan.solver.engine_version,
            plan.solver.adapter_version,
        )
        or (
            data.revision_id,
            data.plan_id,
            data.revision_hash,
            data.plan_hash,
            data.compiled_hash,
            data.engine,
            data.engine_version,
            data.adapter_version,
            data.recovery_version,
        )
        != (
            model.revision_id,
            plan.plan_id,
            model.revision_hash,
            plan.plan_hash,
            model.compiled_hash,
            plan.solver.engine,
            plan.solver.engine_version,
            plan.solver.adapter_version,
            plan.solver.recovery_version,
        )
        or data.dof_map != model.dof_map
        or data.nodes != model.nodes
        or tuple(c.case_id for c in data.cases) != plan.request.case_ids
    ):
        raise BackendError(
            "RESULT_BINDING_INVALID", "Raw result/manifest differs from frozen model and plan"
        )
    settings = plan.execution.settings.postprocessing
    if settings.implementation_hash != implementation_hash():
        raise BackendError(
            "PINNED_POSTPROCESSOR_UNAVAILABLE", "Frozen postprocessor implementation differs"
        )
    if settings.version != VERSION or plan.request.kind != "linear_static":
        raise BackendError("UNSUPPORTED_FEATURE", "Unverified postprocessor or analysis kind")
    declared = {c.id for c in model.cases}
    if any(c.id in declared for c in settings.combinations) or any(
        e.id in declared for e in settings.envelopes
    ):
        raise BackendError(
            "RESULT_COMBINATION_INVALID", "Derived result ID shadows a declared model case"
        )
    factors = pattern_factors(model)
    cases = tuple(
        CaseVectors(
            c.case_id,
            np.asarray(c.displacements),
            np.asarray(c.applied_loads),
            np.asarray(c.reactions),
        )
        for c in data.cases
    )
    views = member_views(raw, model)
    cases, views = add_cases(
        cases,
        views,
        factors,
        settings,
        any(e.prescribed_value not in (None, 0.0) for e in model.dof_map.entries),
    )
    if not all(np.isfinite(v).all() for c in cases for v in (c.u, c.f, c.r)):
        raise BackendError("NONFINITE_RESULT", "Static combination overflow")
    requested = set(plan.request.output_fields)
    require_members = bool({"member_force", "member_displacement"} & requested)
    report = check_quality(
        model, data.stiffness, cases, views, factors, settings.policy, require_members
    )
    rows: list[ResultField] = []

    def append(**values: object) -> None:
        if len(rows) >= settings.max_field_rows:
            raise BackendError(
                "POSTPROCESSING_RESOURCE_LIMIT", "Normalized field row limit exceeded"
            )
        components = values["components"]
        assert isinstance(components, tuple)
        values["availability"] = tuple(v is not None for v in components)
        rows.append(ResultField.model_validate(values))

    for case in cases:
        for node in model.nodes:
            entries = {e.dof: e for e in model.dof_map.entries if e.node_id == node.source_id}
            for name, unit, location, dofs, values in (
                ("nodal_translation", "m", "node", ("UX", "UY", "UZ"), case.u),
                ("nodal_rotation", "rad", "node", ("RX", "RY", "RZ"), case.u),
                ("support_force", "N", "support", ("UX", "UY", "UZ"), case.r),
                ("support_moment", "N*m", "support", ("RX", "RY", "RZ"), case.r),
            ):
                if name not in requested:
                    continue
                components = tuple(
                    float(values[entries[d].index])
                    if d in entries
                    and (location == "node" or entries[d].prescribed_value is not None)
                    else None
                    for d in dofs
                )
                append(
                    field=name,
                    unit=unit,
                    location=location,
                    coordinate_system="global",
                    entity_id=node.source_id,
                    analysis_entity_id=node.analysis_id,
                    case_id=case.id,
                    component_names=dofs
                    if location == "node"
                    else (("FX", "FY", "FZ") if unit == "N" else ("MX", "MY", "MZ")),
                    components=components,
                    coordinates=node.coordinates,
                )
    append_member_rows(views, requested, append)
    fields = tuple(rows)
    raw_hash = checksum(raw.model_dump(mode="json"))
    metadata = NormalizationMetadata(
        implementation_hash=settings.implementation_hash,
        policy_hash=checksum(settings.model_dump(mode="json")),
        raw_checksum=raw_hash,
        revision_hash=model.revision_hash,
        plan_hash=plan.plan_hash,
        compiled_hash=model.compiled_hash,
        quality=report,
        summary=ResultSummary(
            field_rows=len(fields),
            case_ids=tuple(c.id for c in cases),
            extrema=summary_extrema(fields),
        ),
        envelopes=envelopes(fields, settings.envelopes, settings.max_field_rows),
    )
    issues = tuple(
        Issue(
            code="QUALITY_" + m.status.upper(),
            message=m.name + ": " + m.basis,
            stage="numerical",
            severity="error" if m.status == "failed" else "warning",
        )
        for m in report.metrics
        if m.status != "passed"
    )
    return ResultBundle(
        manifest=manifest.model_copy(
            update={"postprocessor_version": VERSION, "raw_checksum": raw_hash}
        ),
        quality=report.status,
        fields=fields,
        issues=issues,
        normalization=metadata,
    )


def normalize(
    raw: RawResult,
    manifest: ResultManifest,
    *,
    model: AnalysisModel | None = None,
    plan: AnalysisPlan | None = None,
) -> ResultBundle:
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _normalize(raw, manifest, model=model, plan=plan)
    except (FloatingPointError, OverflowError) as exc:
        raise BackendError("NONFINITE_RESULT", "Non-finite postprocessing arithmetic") from exc
