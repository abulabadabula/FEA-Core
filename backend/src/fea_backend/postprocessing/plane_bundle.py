"""Frozen production plane raw -> shared rows, independently checked before publication."""

import json

from fea_backend.domain.compilation import DofEntry
from fea_backend.domain.contracts import (
    AnalysisModel,
    AnalysisPlan,
    RawResult,
    ResultBundle,
    ResultField,
    ResultManifest,
)
from fea_backend.domain.models import CanonicalModel, Issue
from fea_backend.domain.plane import PlaneCheckSettings, PlaneSolveRequest
from fea_backend.domain.results import NormalizationMetadata, QualityReport, ResultSummary
from fea_backend.errors import BackendError
from fea_backend.postprocessing.combinations import envelopes, summary_extrema
from fea_backend.postprocessing.inputs import member_views
from fea_backend.postprocessing.member_rows import append_member_rows
from fea_backend.postprocessing.plane import assess_response, check_plane
from fea_backend.postprocessing.plane_combinations import derive_response
from fea_backend.postprocessing.version import VERSION, implementation_hash


def normalize_plane(
    raw: RawResult, manifest: ResultManifest, model: AnalysisModel, plan: AnalysisPlan
) -> ResultBundle:
    # The caller has already revalidated the JSON payload and frozen plan/model hash.
    from fea_backend.postprocessing.processor import checksum

    data = raw.plane_data
    assert data is not None and plan.execution is not None
    settings = plan.execution.settings.postprocessing
    assert settings is not None
    result = data.result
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
            data.plan_hash,
            data.engine,
            data.engine_version,
            data.adapter_version,
            data.recovery_version,
        )
        != (
            model.revision_id,
            plan.plan_id,
            plan.plan_hash,
            plan.solver.engine,
            plan.solver.engine_version,
            plan.solver.adapter_version,
            plan.solver.recovery_version,
        )
        or result.revision_hash != model.revision_hash
        or result.compiled_hash != model.compiled_hash
        or result.dof_map != model.dof_map
        or result.system is None
        or result.system.nodes != model.nodes
        or tuple(c.case_id for c in result.cases) != plan.request.case_ids
        or plan.execution.result_schema_version != data.schema_version
        or plan.execution.result_stage != "raw"
        or plan.execution.recovery_version != data.recovery_version
        or raw.fields
    ):
        raise BackendError(
            "RESULT_BINDING_INVALID", "Plane raw/manifest differs from frozen model and plan"
        )
    if settings.implementation_hash != implementation_hash():
        raise BackendError(
            "PINNED_POSTPROCESSOR_UNAVAILABLE", "Frozen postprocessor implementation differs"
        )
    mixed = any(e.kind in {"frame2d", "truss2d"} for e in model.elements)
    requested = set(plan.request.output_fields)
    supported = {"nodal_translation", "support_force", "plane_stress", "plane_strain"}
    if mixed:
        supported |= {"nodal_rotation", "support_moment", "member_force", "member_displacement"}
    if (
        settings.version != VERSION
        or plan.request.kind != "linear_static"
        or not requested <= supported
    ):
        raise BackendError("UNSUPPORTED_FEATURE", "Unsupported plane postprocessing request")
    declared = {c.id for c in model.cases}
    if any(c.id in declared for c in settings.combinations) or any(
        e.id in declared for e in settings.envelopes
    ):
        raise BackendError(
            "RESULT_COMBINATION_INVALID", "Derived result ID shadows a declared case"
        )
    total_cases = len(result.cases) + len(settings.combinations)
    points = (
        sum(len(e.points) for e in result.plane_elements if e.case_id == result.cases[0].case_id)
        * total_cases
    )
    count = (
        total_cases
        * len(model.nodes)
        * len(
            requested & {"nodal_translation", "support_force", "nodal_rotation", "support_moment"}
        )
    )
    count += points * len(requested & {"plane_stress", "plane_strain"})
    if count > settings.max_field_rows:
        raise BackendError(
            "POSTPROCESSING_RESOURCE_LIMIT", "Normalized plane field row limit exceeded"
        )
    member_stations = next(
        (o.value for o in plan.execution.settings.solver_options if o.name == "member_stations"), 11
    )
    if isinstance(member_stations, bool) or not isinstance(member_stations, int):
        raise BackendError("RESULT_BINDING_INVALID", "Frozen member sampling option is invalid")
    request = PlaneSolveRequest(
        model=CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"]),
        revision_id=model.revision_id,
        compiler=plan.execution.settings.compiler,
        case_ids=plan.request.case_ids,
        member_stations=member_stations,
    )
    checked = check_plane(
        request, result, PlaneCheckSettings(policy=settings.policy, allow_mixed=mixed)
    )
    derived, factors = derive_response(model, result, settings)
    quality = checked.quality
    if derived is not None:
        assessment = assess_response(
            model,
            request,
            derived,
            PlaneCheckSettings(policy=settings.policy, allow_mixed=mixed),
            factors,
        )
        metrics = (*quality.metrics, *assessment.metrics)
        quality = QualityReport(
            policy=settings.policy,
            metrics=metrics,
            status="failed"
            if any(m.status == "failed" for m in metrics)
            else "warning"
            if any(m.status == "warning" for m in metrics)
            else "passed",
            equilibrium_origin=quality.equilibrium_origin,
        )
    responses = (result,) if derived is None else (result, derived)
    cases = tuple(c for response in responses for c in response.cases)
    plane_elements = tuple(e for response in responses for e in response.plane_elements)
    derived_ids = {c.id for c in settings.combinations}
    entries: dict[str, dict[str, DofEntry]] = {node.source_id: {} for node in model.nodes}
    for entry in model.dof_map.entries:
        entries[entry.node_id][entry.dof] = entry
    rows: list[ResultField] = []

    def append(**values: object) -> None:
        if len(rows) >= settings.max_field_rows:
            raise BackendError(
                "POSTPROCESSING_RESOURCE_LIMIT", "Normalized plane field row limit exceeded"
            )
        components = values["components"]
        assert isinstance(components, tuple)
        values["availability"] = tuple(v is not None for v in components)
        rows.append(ResultField.model_validate(values))

    for case in cases:
        for node in model.nodes:
            by_dof = entries[node.source_id]
            for name, unit, location, values, dofs, names in (
                (
                    "nodal_translation",
                    "m",
                    "node",
                    case.displacements,
                    ("UX", "UY", "UZ"),
                    ("UX", "UY", "UZ"),
                ),
                (
                    "nodal_rotation",
                    "rad",
                    "node",
                    case.displacements,
                    ("RX", "RY", "RZ"),
                    ("RX", "RY", "RZ"),
                ),
                (
                    "support_force",
                    "N",
                    "support",
                    case.reactions,
                    ("UX", "UY", "UZ"),
                    ("FX", "FY", "FZ"),
                ),
                (
                    "support_moment",
                    "N*m",
                    "support",
                    case.reactions,
                    ("RX", "RY", "RZ"),
                    ("MX", "MY", "MZ"),
                ),
            ):
                if name not in requested:
                    continue
                components = tuple(
                    values[by_dof[d].index]
                    if d in by_dof
                    and (location == "node" or by_dof[d].prescribed_value is not None)
                    else None
                    for d in dofs
                )
                rows.append(
                    ResultField.model_validate(
                        dict(
                            field=name,
                            unit=unit,
                            location=location,
                            coordinate_system="global",
                            entity_id=node.source_id,
                            analysis_entity_id=node.analysis_id,
                            case_id=case.case_id,
                            component_names=names,
                            components=components,
                            availability=tuple(v is not None for v in components),
                            coordinates=node.coordinates,
                        )
                    )
                )
    elements = {e.source_id: e for e in model.elements}
    for element in plane_elements:
        for index, point in enumerate(element.points):
            for name, unit, tensor_names, tensor_values in (
                (
                    "plane_stress",
                    "Pa",
                    ("SXX", "SYY", "TXY", "SZZ"),
                    (*point.stress, point.sigma_zz),
                ),
                (
                    "plane_strain",
                    "1",
                    ("EXX", "EYY", "GXY", "EZZ"),
                    (*point.strain, point.epsilon_zz),
                ),
            ):
                if name in requested:
                    rows.append(
                        ResultField.model_validate(
                            dict(
                                field=name,
                                unit=unit,
                                location="integration_point",
                                coordinate_system="global",
                                entity_id=element.entity_id,
                                analysis_entity_id=elements[element.entity_id].analysis_id,
                                case_id=element.case_id,
                                component_names=tensor_names,
                                components=tensor_values,
                                availability=(True,) * 4,
                                point_index=index,
                                natural_coordinates=point.natural_coordinates,
                                coordinates=point.coordinates,
                                topology=element.topology,
                                formulation=element.formulation,
                                integration_measure=point.integration_measure,
                                basis="linear_combination_at_integration_points_global_XY"
                                if element.case_id in derived_ids
                                else element.basis,
                            )
                        )
                    )
    if mixed:
        views = member_views(raw, model)
        if derived is not None:
            derived_raw = raw.model_copy(
                update={"plane_data": data.model_copy(update={"result": derived})}
            )
            views += member_views(derived_raw, model, factors_override=factors)
        append_member_rows(views, requested, append)
    fields = tuple(rows)
    if plan.execution.mesh is not None:
        parents = {e.input_id: e for e in plan.execution.mesh.elements}
        lengths = {e.source_id: e.measure for e in model.elements}

        def source_row(row: ResultField) -> ResultField:
            if row.location == "integration_point":
                return row.model_copy(
                    update=dict(
                        entity_id=parents[row.entity_id].source_id, mesh_cell_id=row.entity_id
                    )
                )
            if row.location == "member_station":
                binding = parents[row.entity_id]
                if binding.member_span_m is not None:
                    assert row.station is not None
                    start, end = binding.member_span_m
                    station = (
                        start
                        if row.station == 0
                        else end
                        if row.station == lengths[row.entity_id]
                        else start + row.station
                    )
                    return row.model_copy(
                        update=dict(
                            entity_id=binding.source_id,
                            station=station,
                            subelement_id=f"{binding.input_id}/{row.subelement_id}",
                        )
                    )
            return row

        fields = tuple(source_row(row) for row in fields)
    raw_hash = checksum(raw.model_dump(mode="json"))
    metadata = NormalizationMetadata(
        implementation_hash=implementation_hash(),
        policy_hash=checksum(settings.model_dump(mode="json")),
        raw_checksum=raw_hash,
        revision_hash=plan.revision_hash,
        mesh=plan.execution.mesh,
        plan_hash=plan.plan_hash,
        compiled_hash=model.compiled_hash,
        axes=("static_case", "entity", "station", "integration_point", "component")
        if mixed
        else ("static_case", "entity", "integration_point", "component"),
        member_signs="traction_on_positive_x_cut_face" if mixed else "not_applicable_plane_tensor",
        quality=quality,
        summary=ResultSummary(
            field_rows=len(fields),
            case_ids=tuple(c.case_id for c in cases),
            extrema=summary_extrema(fields),
            extrema_basis="member_polynomial_candidates_and_raw_integration_points"
            if mixed
            else "raw_integration_points",
            stress_scope="member_axial_only_and_plane_tensor_including_sigma_zz"
            if mixed
            else "plane_tensor_including_sigma_zz",
        ),
        envelopes=envelopes(fields, settings.envelopes, settings.max_field_rows),
    )
    return ResultBundle(
        manifest=manifest.model_copy(
            update={"postprocessor_version": VERSION, "raw_checksum": raw_hash}
        ),
        quality=quality.status,
        fields=fields,
        normalization=metadata,
        issues=raw.diagnostics
        + tuple(
            Issue(code=w, message=w, stage="numerical", severity="warning") for w in result.warnings
        ),
    )
