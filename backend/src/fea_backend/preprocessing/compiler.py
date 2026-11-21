"""Compile explicit supported elements into immutable indexed data. No solver runs here."""

import json
from typing import cast

from fea_backend.domain.compilation import (
    CompiledCase,
    CompiledElement,
    CompiledLoad,
    CompiledNode,
    CompiledPattern,
    CompileRequest,
    DofEntry,
    DofMap,
    PluginProvenance,
)
from fea_backend.domain.contracts import AnalysisModel, CompilationResult, EntityMap
from fea_backend.domain.models import (
    CanonicalModel,
    Dof,
    EdgeTractionLoad,
    Frame2D,
    Frame3D,
    Issue,
    NodalLoad,
    Node,
    NormalPressureLoad,
    StaticCase,
    Truss2D,
    Vector,
)
from fea_backend.domain.serialization import canonical_bytes, content_hash, digest
from fea_backend.domain.spatial_connections import RigidFrameGeometry
from fea_backend.preprocessing.geometry import (
    IDENTITY_AXES,
    cross,
    dot,
    frame_axes,
    norm,
    plane_jacobians,
    sub,
)
from fea_backend.preprocessing.validation import DOFS, ModelValidator, active_dofs, case_order

COMPILER_VERSION = "fea-compiler/1"


def _exact_axial_truss_load(
    element: CompiledElement,
    nodes: list[CompiledNode],
    global_values: Vector,
    local_values: Vector,
) -> Vector:
    """Remove transform residue only for source vectors provably parallel in binary64."""
    if element.kind == "truss2d":
        direction = sub(
            nodes[element.node_indices[1]].coordinates,
            nodes[element.node_indices[0]].coordinates,
        )
        if global_values[2] == 0.0 and cross(global_values, direction) == (0.0, 0.0, 0.0):
            return (local_values[0], 0.0, 0.0)
    return local_values


def compile_model(model: CanonicalModel, request: CompileRequest) -> CompilationResult:
    frozen = canonical_bytes(model)
    report = ModelValidator().report(model, request.settings)
    if content_hash(model) != request.revision_hash:
        issue = Issue(
            code="REVISION_HASH_MISMATCH",
            message="Compile input differs from requested revision hash",
            stage="input",
        )
        report = report.model_copy(
            update={"issues": (*report.issues, issue), "compilation_ready": False}
        )
    if not report.compilation_ready:
        return CompilationResult(report=report, model=None)
    active = active_dofs(
        model,
        shells=request.settings.shell_policy != "reject",
        surface_types=request.settings.shell_policy
        in {"rectangular_surface_cartesian", "planar_surface_cartesian"},
        surface_policy=request.settings.shell_policy,
    )
    prescribed = {(s.node_id, dof): 0.0 for s in model.supports for dof in s.fixed_dofs}
    prescribed.update(
        {(v.node_id, v.dof): v.value for v in request.settings.prescribed_displacements}
    )
    spatial_reduction = None
    rigid_ends: dict[str, RigidFrameGeometry] = {}
    generated_origins: dict[str, tuple[str, str]] = {}
    extra_nodes: tuple[Node, ...] = ()
    if request.settings.constraint_policy == "spatial_rigid_3d":
        from fea_backend.preprocessing.spatial_connections import prepare_spatial

        spatial_reduction, extra_nodes, rigid_ends, generated_origins, active = prepare_spatial(
            model,
            active,
            prescribed,
            request.settings.constraint_policy,
            request.settings.length_tolerance,
            request.settings.topology_check_budget,
        )
    source_nodes = sorted((*model.nodes, *extra_nodes), key=lambda n: n.id)
    nodes: list[CompiledNode] = []
    entries: list[DofEntry] = []
    indices: dict[tuple[str, str], int] = {}
    mappings: list[EntityMap] = []
    for i, node in enumerate(source_nodes):
        analysis_id = f"an:node:{i}"
        node_dofs = []
        for dof in active[node.id]:
            index = len(entries)
            indices[node.id, dof] = index
            node_dofs.append(index)
            entries.append(
                DofEntry(
                    index=index,
                    node_id=node.id,
                    analysis_node_id=analysis_id,
                    dof=dof,
                    prescribed_value=prescribed.get((node.id, dof)),
                )
            )
        nodes.append(
            CompiledNode(
                generated_for_member=generated_origins[node.id][0]
                if node.id in generated_origins
                else None,
                rigid_reference_node_id=generated_origins[node.id][1]
                if node.id in generated_origins
                else None,
                analysis_id=analysis_id,
                source_id=node.id,
                solver_index=i,
                coordinates=node.coordinates,
                dof_indices=tuple(node_dofs),
            )
        )
        mappings.append(
            EntityMap(
                analysis_entity_id=analysis_id,
                source_entity_id=generated_origins[node.id][1]
                if node.id in generated_origins
                else node.id,
                entity_kind="node",
                solver_index=i,
            )
        )
    nodes_by_id = {n.source_id: n for n in nodes}
    sections = {s.id: s for s in model.sections}
    elements: list[CompiledElement] = []
    for i, element in enumerate(sorted(model.elements, key=lambda e: e.id)):
        actual_nodes = (
            rigid_ends[element.id].face_node_ids if element.id in rigid_ends else element.node_ids
        )
        points = tuple(nodes_by_id[n].coordinates for n in actual_nodes)
        section = sections[element.section_id]
        axes = IDENTITY_AXES
        jacobians: tuple[float, ...] = ()
        releases_i: tuple[Dof, ...] = ()
        releases_j: tuple[Dof, ...] = ()
        kind: str
        dofs: tuple[Dof, ...]
        if isinstance(element, (Truss2D, Frame2D, Frame3D)):
            kind = element.kind
            rotation = element.rotation if isinstance(element, Frame3D) else 0.0
            axes, _ = frame_axes(
                points[0], points[1], model.dimension, rotation, request.settings.reference_axis
            )
            measure = norm(sub(points[1], points[0]))
            dofs = (
                ("UX", "UY")
                if isinstance(element, Truss2D)
                else ("UX", "UY", "RZ")
                if isinstance(element, Frame2D)
                else DOFS
            )
            if isinstance(element, (Frame2D, Frame3D)):
                releases_i, releases_j = element.releases_i, element.releases_j
        elif model.dimension == 3 and element.formulation in {
            "Shell-Thick",
            "Shell-Thin",
            "Plate-Thin",
            "Membrane",
        }:
            from fea_backend.preprocessing.planar_geometry import mapped_jacobians
            from fea_backend.preprocessing.shell_geometry import shell_dofs, surface_geometry

            kind = "shell3" if len(points) == 3 else "shell4"
            axes, measure, local = surface_geometry(
                points, element.formulation, request.settings.shell_policy
            )
            dofs = shell_dofs(points, element.formulation, request.settings.shell_policy)
            jacobians = (
                mapped_jacobians(local)
                if request.settings.shell_policy == "planar_surface_cartesian"
                else (measure / 4,) * 4
            )
        else:
            kind = "plane3" if len(points) == 3 else "plane4"
            dofs = ("UX", "UY")
            jacobians = plane_jacobians(points)
            # Translate to an element origin to avoid cancellation at survey/global offsets.
            shifted = tuple(sub(p, points[0]) for p in points)
            measure = (
                sum(
                    a[0] * b[1] - b[0] * a[1]
                    for a, b in zip(shifted, (*shifted[1:], shifted[0]), strict=True)
                )
                / 2
            )
        analysis_id = f"an:element:{i}"
        elements.append(
            CompiledElement.model_validate(
                dict(
                    analysis_id=analysis_id,
                    rigid_ends=rigid_ends.get(element.id),
                    stiffness_modifiers=getattr(element, "stiffness_modifiers", None),
                    source_id=element.id,
                    solver_index=i,
                    kind=kind,
                    formulation=element.formulation,
                    node_indices=tuple(nodes_by_id[n].solver_index for n in actual_nodes),
                    dof_indices=tuple(indices[n, dof] for n in actual_nodes for dof in dofs),
                    local_axes=axes,
                    measure=measure,
                    jacobians=jacobians,
                    section=section,
                    releases_i=releases_i,
                    releases_j=releases_j,
                )
            )
        )
        mappings.append(
            EntityMap(
                analysis_entity_id=analysis_id,
                source_entity_id=element.id,
                entity_kind="element",
                solver_index=i,
            )
        )
    elements_by_id = {e.source_id: e for e in elements}
    loads: list[CompiledLoad] = []
    for load in sorted(model.loads, key=lambda item: item.id):
        if isinstance(load, NodalLoad):
            values = tuple(
                (indices[load.target_id, dof], value)
                for dof, value in zip(DOFS, (*load.force, *load.moment), strict=True)
                if value != 0
            )
            loads.append(
                CompiledLoad(
                    source_id=load.id,
                    pattern_id=load.pattern_id,
                    target_analysis_id=nodes_by_id[load.target_id].analysis_id,
                    kind="nodal",
                    coordinate_system="global",
                    nodal_values=values,
                )
            )
        else:
            target = elements_by_id[load.target_id]
            values3 = load.value
            if load.kind == "uniform_frame" and load.coordinate_system == "global":
                values3 = cast(Vector, tuple(dot(row, values3) for row in target.local_axes))
                values3 = _exact_axial_truss_load(target, nodes, load.value, values3)
            loads.append(
                CompiledLoad.model_validate(
                    dict(
                        source_id=load.id,
                        pattern_id=load.pattern_id,
                        target_analysis_id=target.analysis_id,
                        kind="surface_traction"
                        if isinstance(load, NormalPressureLoad)
                        else load.kind,
                        coordinate_system=(
                            load.coordinate_system
                            if target.kind in {"shell3", "shell4"}
                            else "local"
                            if load.kind == "uniform_frame"
                            else "global"
                        ),
                        values=values3,
                        **({"edge": load.edge} if isinstance(load, EdgeTractionLoad) else {}),
                    )
                )
            )
    materials = {m.id: m for m in model.materials}
    patterns = sorted(model.load_patterns, key=lambda p: p.id)
    for pi, pattern in enumerate(patterns):
        if pattern.self_weight_multiplier == 0:
            continue
        assert model.gravity is not None  # validated explicit gravity/density; no inferred values
        for ei, compiled_element in enumerate(elements):
            material = materials[compiled_element.section.material_id]
            assert material.mass_density is not None
            area = (
                compiled_element.section.A
                if compiled_element.section.kind == "truss2d"
                or compiled_element.section.kind == "frame2d"
                or compiled_element.section.kind == "frame3d"
                else compiled_element.section.thickness
                if compiled_element.kind in {"shell3", "shell4"}
                and compiled_element.section.kind == "surface"
                else 1.0
            )
            vector = cast(
                Vector,
                tuple(
                    g * material.mass_density * area * pattern.self_weight_multiplier
                    for g in model.gravity
                ),
            )
            frame = compiled_element.kind in {"truss2d", "frame2d", "frame3d"}
            if frame:
                global_vector = vector
                vector = cast(
                    Vector, tuple(dot(row, vector) for row in compiled_element.local_axes)
                )
                vector = _exact_axial_truss_load(compiled_element, nodes, global_vector, vector)
            loads.append(
                CompiledLoad(
                    source_id=f"sw:{pi}:{ei}",
                    pattern_id=pattern.id,
                    target_analysis_id=compiled_element.analysis_id,
                    kind="uniform_frame"
                    if frame
                    else "surface_traction"
                    if compiled_element.kind in {"shell3", "shell4"}
                    else "body_force",
                    coordinate_system="local" if frame else "global",
                    values=vector,
                    origin="self_weight",
                )
            )
    cases = {case.id: case for case in model.load_cases}
    combinations = {combo.id: combo for combo in model.load_combinations}
    compiled_cases = []
    for case_id in case_order(model):
        case = cases.get(case_id)
        if isinstance(case, StaticCase):
            compiled_cases.append(CompiledCase(id=case.id, kind=case.kind, patterns=case.patterns))
        else:
            combo = combinations[case_id]
            compiled_cases.append(
                CompiledCase(
                    id=combo.id,
                    kind=combo.kind,
                    cases=combo.cases,
                    dependencies=tuple(v.case_id for v in combo.cases),
                )
            )
    if rigid_ends:
        from fea_backend.preprocessing.rigid_zone_loads import append_rigid_zone_loads

        append_rigid_zone_loads(model, loads, elements, nodes, indices)
    equal_reduction = None
    diaphragm_reduction = None
    body_reduction = None
    plugins: tuple[PluginProvenance, ...] = ()
    if request.settings.constraint_policy == "spatial_rigid_3d":
        assert spatial_reduction is not None
        plugins = (
            PluginProvenance(
                kind="mpc",
                version=spatial_reduction.version,
                input_hash=request.revision_hash,
                output_hash=digest(spatial_reduction.model_dump_json().encode()),
            ),
        )
    elif model.constraints and request.settings.constraint_policy in {
        "body_rigid_offline",
        "body_rigid_2d",
    }:
        from fea_backend.preprocessing.body import compile_body

        body_reduction, body_issues = compile_body(
            model,
            active,
            prescribed,
            request.settings.topology_check_budget,
            request.settings.length_tolerance,
        )
        if body_issues or body_reduction is None:
            raise ValueError("Validated Body compilation was not reproducible")
        if request.settings.constraint_policy == "body_rigid_2d":
            body_reduction = body_reduction.model_copy(
                update={"application": "native_transform_once"}
            )
        plugins = (
            PluginProvenance(
                kind="mpc",
                version=body_reduction.version,
                input_hash=request.revision_hash,
                output_hash=digest(body_reduction.model_dump_json().encode()),
            ),
        )
    elif model.constraints and request.settings.constraint_policy in {
        "diaphragm_xy_2d_offline",
        "diaphragm_xy_2d",
    }:
        from fea_backend.preprocessing.diaphragm import compile_diaphragm

        diaphragm_reduction, diaphragm_issues = compile_diaphragm(
            model,
            active,
            prescribed,
            request.settings.topology_check_budget,
            request.settings.length_tolerance,
        )
        if diaphragm_issues or diaphragm_reduction is None:
            raise ValueError("Validated diaphragm compilation was not reproducible")
        if request.settings.constraint_policy == "diaphragm_xy_2d":
            diaphragm_reduction = diaphragm_reduction.model_copy(
                update={"application": "native_transform_once"}
            )
        plugins = (
            PluginProvenance(
                kind="mpc",
                version=diaphragm_reduction.version,
                input_hash=request.revision_hash,
                output_hash=digest(diaphragm_reduction.model_dump_json().encode()),
            ),
        )
    elif model.constraints:
        from fea_backend.preprocessing.equal import compile_equal

        equal_reduction, equal_issues = compile_equal(
            model, active, prescribed, request.settings.topology_check_budget
        )
        if equal_issues or equal_reduction is None:
            raise ValueError("Validated Equal compilation was not reproducible")
        if request.settings.constraint_policy == "equal_2d":
            equal_reduction = equal_reduction.model_copy(
                update={"application": "native_transform_once"}
            )
        plugins = (
            PluginProvenance(
                kind="mpc",
                version=equal_reduction.version,
                input_hash=request.revision_hash,
                output_hash=digest(equal_reduction.model_dump_json().encode()),
            ),
        )
    result = AnalysisModel(
        spatial_reduction=spatial_reduction,
        body_reduction=body_reduction,
        diaphragm_reduction=diaphragm_reduction,
        equal_reduction=equal_reduction,
        plugin_provenance=plugins,
        revision_id=request.revision_id,
        revision_hash=request.revision_hash,
        compiler_version=COMPILER_VERSION,
        settings=request.settings,
        settings_hash=report.settings_hash,
        canonical_snapshot=frozen,
        dofs=tuple((entry.node_id, entry.dof) for entry in entries),
        entity_map=tuple(mappings),
        dof_map=DofMap(
            entries=tuple(entries),
            free_indices=tuple(e.index for e in entries if e.prescribed_value is None),
            constrained_indices=tuple(e.index for e in entries if e.prescribed_value is not None),
        ),
        nodes=tuple(nodes),
        elements=tuple(elements),
        materials=tuple(sorted(model.materials, key=lambda m: m.id)),
        patterns=tuple(
            CompiledPattern(id=p.id, name=p.name, self_weight_multiplier=p.self_weight_multiplier)
            for p in patterns
        ),
        loads=tuple(loads),
        cases=tuple(compiled_cases),
    )
    fingerprint = digest(
        json.dumps(
            result.model_dump(mode="json", exclude={"compiled_hash"}),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    )
    result = result.model_copy(update={"compiled_hash": fingerprint})
    return CompilationResult(report=report, model=result)
