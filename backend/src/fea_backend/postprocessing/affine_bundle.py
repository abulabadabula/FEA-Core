"""Common physical/constraint masks and source member rows for static affine engines."""

from collections.abc import Sequence

from fea_backend.domain.body_results import BodyCaseResult
from fea_backend.domain.compilation import DofEntry
from fea_backend.domain.contracts import (
    AnalysisModel,
    AnalysisPlan,
    RawResult,
    ResultBundle,
    ResultField,
    ResultManifest,
)
from fea_backend.domain.diaphragm_results import DiaphragmCaseResult
from fea_backend.domain.equal_results import EqualCaseResult
from fea_backend.domain.models import Issue
from fea_backend.domain.numerics import NativeMemberResult
from fea_backend.domain.results import NormalizationMetadata, QualityReport, ResultSummary
from fea_backend.errors import BackendError
from fea_backend.postprocessing.combinations import summary_extrema
from fea_backend.postprocessing.inputs import member_views_from_members
from fea_backend.postprocessing.member_rows import append_member_rows
from fea_backend.postprocessing.version import VERSION, implementation_hash


def finish_affine(
    raw: RawResult,
    manifest: ResultManifest,
    model: AnalysisModel,
    plan: AnalysisPlan,
    cases: Sequence[EqualCaseResult | DiaphragmCaseResult | BodyCaseResult],
    members: tuple[NativeMemberResult, ...],
    quality: QualityReport,
    participating: set[int],
) -> ResultBundle:
    from fea_backend.postprocessing.processor import checksum

    assert plan.execution is not None
    settings = plan.execution.settings.postprocessing
    assert settings is not None
    factors: dict[str, dict[str, float]] = {}
    for declared_case in model.cases:
        row: dict[str, float] = {}
        for term in declared_case.patterns:
            row[term.pattern_id] = row.get(term.pattern_id, 0.0) + term.factor
        factors[declared_case.id] = row
    views = member_views_from_members(members, model, factors_override=factors)
    requested = set(plan.request.output_fields)
    rows: list[ResultField] = []

    def append(**values: object) -> None:
        if len(rows) >= settings.max_field_rows:
            raise BackendError("POSTPROCESSING_RESOURCE_LIMIT", "Affine field row budget exceeded")
        components = values["components"]
        assert isinstance(components, tuple)
        values["availability"] = tuple(v is not None for v in components)
        rows.append(ResultField.model_validate(values))

    by_node: dict[str, dict[str, DofEntry]] = {n.source_id: {} for n in model.nodes}
    for entry in model.dof_map.entries:
        by_node[entry.node_id][entry.dof] = entry
    for case in cases:
        for node in model.nodes:
            entries = by_node[node.source_id]
            for name, unit, location, dofs, names, values in (
                (
                    "nodal_translation",
                    "m",
                    "node",
                    ("UX", "UY", "UZ"),
                    ("UX", "UY", "UZ"),
                    case.displacements,
                ),
                (
                    "nodal_rotation",
                    "rad",
                    "node",
                    ("RX", "RY", "RZ"),
                    ("RX", "RY", "RZ"),
                    case.displacements,
                ),
                (
                    "support_force",
                    "N",
                    "support",
                    ("UX", "UY", "UZ"),
                    ("FX", "FY", "FZ"),
                    case.support_reactions,
                ),
                (
                    "support_moment",
                    "N*m",
                    "support",
                    ("RX", "RY", "RZ"),
                    ("MX", "MY", "MZ"),
                    case.support_reactions,
                ),
                (
                    "constraint_force",
                    "N",
                    "node",
                    ("UX", "UY", "UZ"),
                    ("FX", "FY", "FZ"),
                    case.constraint_forces,
                ),
                (
                    "constraint_moment",
                    "N*m",
                    "node",
                    ("RX", "RY", "RZ"),
                    ("MX", "MY", "MZ"),
                    case.constraint_forces,
                ),
            ):
                if name not in requested:
                    continue
                components = tuple(
                    values[entries[d].index]
                    if d in entries
                    and (location != "support" or entries[d].prescribed_value is not None)
                    and (not name.startswith("constraint_") or entries[d].index in participating)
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
                    case_id=case.case_id,
                    component_names=names,
                    components=components,
                    coordinates=node.coordinates,
                )
    append_member_rows(views, requested, append)
    fields = tuple(rows)
    raw_hash = checksum(raw.model_dump(mode="json"))
    metadata = NormalizationMetadata(
        implementation_hash=implementation_hash(),
        policy_hash=checksum(settings.model_dump(mode="json")),
        raw_checksum=raw_hash,
        revision_hash=model.revision_hash,
        plan_hash=plan.plan_hash,
        compiled_hash=model.compiled_hash,
        quality=quality,
        summary=ResultSummary(
            field_rows=len(fields), case_ids=plan.request.case_ids, extrema=summary_extrema(fields)
        ),
    )
    return ResultBundle(
        manifest=manifest.model_copy(
            update={"postprocessor_version": VERSION, "raw_checksum": raw_hash}
        ),
        quality=quality.status,
        normalization=metadata,
        fields=fields,
        issues=raw.diagnostics
        + tuple(
            Issue(
                code="QUALITY_" + m.status.upper(),
                message=m.name + ": " + m.basis,
                stage="numerical",
                severity="error" if m.status == "failed" else "warning",
            )
            for m in quality.metrics
            if m.status != "passed"
        ),
    )
