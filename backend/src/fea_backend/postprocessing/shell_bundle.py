"""Frozen native shell raw -> shared fields, independent quality and provenance."""

import numpy as np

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
from fea_backend.errors import BackendError
from fea_backend.postprocessing.buildings import aggregate_building
from fea_backend.postprocessing.combinations import summary_extrema
from fea_backend.postprocessing.member_rows import append_member_rows
from fea_backend.postprocessing.mesh_rows import source_mesh_rows
from fea_backend.postprocessing.shell import check
from fea_backend.postprocessing.version import VERSION, implementation_hash


def normalize_shell(
    raw: RawResult, manifest: ResultManifest, model: AnalysisModel, plan: AnalysisPlan
) -> ResultBundle:
    from fea_backend.postprocessing.processor import checksum

    data = raw.shell_data
    assert data is not None and plan.execution is not None
    settings = plan.execution.settings.postprocessing
    assert settings is not None
    if settings.implementation_hash != implementation_hash() or settings.version != VERSION:
        raise BackendError("PINNED_POSTPROCESSOR_UNAVAILABLE", "Shell postprocessor pin differs")
    if settings.combinations or settings.envelopes:
        raise BackendError(
            "UNSUPPORTED_FEATURE",
            "Derived shell combinations/envelopes not yet verified; use signed source cases",
        )
    if (
        manifest.revision_id,
        manifest.plan_id,
        manifest.attempt_id,
        manifest.engine,
        manifest.engine_version,
        manifest.adapter_version,
    ) != (
        model.revision_id,
        plan.plan_id,
        raw.attempt_id,
        plan.solver.engine,
        plan.solver.engine_version,
        plan.solver.adapter_version,
    ):
        raise BackendError("RESULT_BINDING_INVALID", "Shell manifest differs from frozen plan")
    if (
        (
            data.revision_id,
            data.revision_hash,
            data.plan_id,
            data.plan_hash,
            data.compiled_hash,
            data.engine,
            data.engine_version,
            data.adapter_version,
            data.recovery_version,
        )
        != (
            model.revision_id,
            model.revision_hash,
            plan.plan_id,
            plan.plan_hash,
            model.compiled_hash,
            plan.solver.engine,
            plan.solver.engine_version,
            plan.solver.adapter_version,
            plan.solver.recovery_version,
        )
        or data.nodes != model.nodes
        or data.dof_map != model.dof_map
        or data.spatial_reduction != model.spatial_reduction
        or tuple(c.case_id for c in data.cases) != plan.request.case_ids
    ):
        raise BackendError("RESULT_BINDING_INVALID", "Shell raw differs from frozen model/plan")
    options = {o.name: o.value for o in plan.execution.settings.solver_options}
    station_count = options.get("member_stations", 11)
    if type(station_count) is not int or not 2 <= station_count <= 101:
        raise BackendError("RESULT_BINDING_INVALID", "Invalid frozen beam station setting")
    for beam in data.submembers:
        for beam_case in beam.cases:
            stations = np.linspace(beam.station_start, beam.station_end, station_count)
            if len(beam_case.samples) != len(stations) or any(
                not np.isclose(s.station, x, rtol=1e-12, atol=1e-12)
                for s, x in zip(beam_case.samples, stations, strict=True)
            ):
                raise BackendError(
                    "RESULT_MAPPING_INVALID", "Missing or changed frozen beam observation grid"
                )
    if not options.get("split_at_existing_nodes", False):
        elements = {e.source_id: e for e in model.elements}
        if any(m.entity_id not in elements for m in data.submembers):
            raise BackendError("RESULT_MAPPING_INVALID", "Unknown source beam")
        if any(
            m.node_ids
            != tuple(model.nodes[i].source_id for i in elements[m.entity_id].node_indices)
            for m in data.submembers
        ):
            raise BackendError("RESULT_MAPPING_INVALID", "Unfrozen beam splitting")
    report, views = check(model, data, settings.policy)
    requested = set(plan.request.output_fields)
    rows: list[ResultField] = []

    def append(**values: object) -> None:
        if len(rows) >= settings.max_field_rows:
            raise BackendError("POSTPROCESSING_RESOURCE_LIMIT", "Shell result row budget exceeded")
        components = values["components"]
        assert isinstance(components, tuple)
        values["availability"] = tuple(v is not None for v in components)
        if values.get("location") == "member_station" and any(
            e.source_id == values.get("entity_id") and e.rigid_ends is not None
            for e in model.elements
        ):
            values["station_reference"] = "elastic_face"
        rows.append(ResultField.model_validate(values))

    for case in data.cases:
        connected = next((c for c in data.connection_cases if c.case_id == case.case_id), None)
        reactions = connected.support_reactions if connected is not None else case.reactions
        for node in model.nodes:
            if node.generated_for_member is not None:
                continue
            entries = {e.dof: e for e in model.dof_map.entries if e.node_id == node.source_id}
            for name, unit, location, dofs, vector, names in (
                (
                    "nodal_translation",
                    "m",
                    "node",
                    ("UX", "UY", "UZ"),
                    case.displacements,
                    ("UX", "UY", "UZ"),
                ),
                (
                    "nodal_rotation",
                    "rad",
                    "node",
                    ("RX", "RY", "RZ"),
                    case.displacements,
                    ("RX", "RY", "RZ"),
                ),
                (
                    "support_force",
                    "N",
                    "support",
                    ("UX", "UY", "UZ"),
                    reactions,
                    ("FX", "FY", "FZ"),
                ),
                (
                    "support_moment",
                    "N*m",
                    "support",
                    ("RX", "RY", "RZ"),
                    reactions,
                    ("MX", "MY", "MZ"),
                ),
            ):
                if name in requested:
                    append(
                        field=name,
                        unit=unit,
                        location=location,
                        coordinate_system="global",
                        entity_id=node.source_id,
                        analysis_entity_id=node.analysis_id,
                        case_id=case.case_id,
                        coordinates=node.coordinates,
                        component_names=names,
                        components=tuple(
                            vector[entries[d].index]
                            if d in entries
                            and (location == "node" or entries[d].prescribed_value is not None)
                            else None
                            for d in dofs
                        ),
                    )
        if connected is not None and model.spatial_reduction is not None:
            participating = {
                t.index
                for e in model.spatial_reduction.equations[model.spatial_reduction.support_count :]
                for t in e.terms
            }
            for node in model.nodes:
                entries = {e.dof: e for e in model.dof_map.entries if e.node_id == node.source_id}
                for name, dofs, names, unit in (
                    ("constraint_force", ("UX", "UY", "UZ"), ("FX", "FY", "FZ"), "N"),
                    ("constraint_moment", ("RX", "RY", "RZ"), ("MX", "MY", "MZ"), "N*m"),
                ):
                    if name in requested and any(
                        d in entries and entries[d].index in participating for d in dofs
                    ):
                        append(
                            field=name,
                            unit=unit,
                            location="node",
                            coordinate_system="global",
                            entity_id=node.source_id,
                            analysis_entity_id=node.analysis_id,
                            case_id=case.case_id,
                            coordinates=node.coordinates,
                            component_names=names,
                            generated_for_member=node.generated_for_member,
                            rigid_reference_node_id=node.rigid_reference_node_id,
                            components=tuple(
                                connected.constraint_actions[entries[d].index]
                                if d in entries and entries[d].index in participating
                                else None
                                for d in dofs
                            ),
                        )
    for member in data.shells:
        for shell_case in member.cases:
            for point in shell_case.points:
                for name, unit, shell_names, values, face in (
                    (
                        "shell_membrane_force",
                        "N/m",
                        ("NXX", "NYY", "NXY"),
                        point.membrane_force,
                        None,
                    ),
                    (
                        "shell_bending_moment",
                        "N*m/m",
                        ("MXX", "MYY", "MXY"),
                        point.bending_moment,
                        None,
                    ),
                    ("shell_shear_force", "N/m", ("QX", "QY"), point.shear_force, None),
                    ("shell_surface_stress", "Pa", ("SXX", "SYY", "TXY"), point.top_stress, "top"),
                    (
                        "shell_surface_stress",
                        "Pa",
                        ("SXX", "SYY", "TXY"),
                        point.bottom_stress,
                        "bottom",
                    ),
                ):
                    applicable = not (
                        member.formulation in {"q4_membrane", "cst_membrane"}
                        and name in {"shell_bending_moment", "shell_shear_force"}
                        or member.formulation == "kirchhoff_adini"
                        and name == "shell_membrane_force"
                    )
                    if name in requested and applicable:
                        append(
                            field=name,
                            unit=unit,
                            location="integration_point",
                            coordinate_system="local",
                            entity_id=member.entity_id,
                            analysis_entity_id=member.analysis_id,
                            case_id=shell_case.case_id,
                            coordinates=point.coordinates,
                            local_axes=member.local_axes,
                            point_index=point.point_index,
                            natural_coordinates=point.natural_coordinates,
                            integration_measure=point.integration_measure,
                            topology="shell3" if len(member.node_ids) == 3 else "shell4",
                            formulation=member.formulation,
                            basis="shell_local_gauss_points",
                            surface_side=face,
                            component_names=shell_names,
                            components=tuple(values),
                        )
    append_member_rows(views, requested, append)
    report = aggregate_building(model, data, requested, report, append)
    fields = source_mesh_rows(tuple(rows), model, plan.execution.mesh)
    raw_hash = checksum(raw.model_dump(mode="json"))
    metadata = NormalizationMetadata(
        implementation_hash=settings.implementation_hash,
        policy_hash=checksum(settings.model_dump(mode="json")),
        raw_checksum=raw_hash,
        revision_hash=plan.revision_hash,
        mesh=plan.execution.mesh,
        plan_hash=plan.plan_hash,
        compiled_hash=model.compiled_hash,
        quality=report,
        axes=("static_case", "entity", "station", "integration_point", "surface_side", "component")
        + (
            ("building_interface", "monitor")
            if any(r.building_location is not None for r in fields)
            else ()
        ),
        summary=ResultSummary(
            field_rows=len(fields),
            case_ids=tuple(c.case_id for c in data.cases),
            extrema=summary_extrema(fields),
            extrema_basis=(
                "building_monitors_interfaces_and_existing_field_candidates"
                if any(r.building_location is not None for r in fields)
                else "shell_gauss_points_and_member_polynomial_candidates"
            ),
            stress_scope="shell_top_bottom_plane_stress_and_member_axial_only",
        ),
    )
    issues = tuple(
        Issue(
            code="QUALITY_" + m.status.upper(),
            message=m.name + ": " + m.basis,
            severity="error" if m.status == "failed" else "warning",
            stage="numerical",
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
