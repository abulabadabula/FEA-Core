"""Structural contract checks. Geometry/DOF/solver checks remain M07's responsibility."""

from fea_backend.domain.models import (
    CanonicalModel,
    EdgeTractionLoad,
    Frame2D,
    Frame3D,
    Issue,
    ModalCase,
    NodalLoad,
    SpectrumCase,
    StaticCase,
    Surface,
    TimeHistoryCase,
    Truss2D,
)


def reference_issues(model: CanonicalModel) -> tuple[Issue, ...]:
    issues: list[Issue] = []

    def fail(pointer: str, entity: str, code: str = "REFERENCE_NOT_FOUND") -> None:
        issues.append(
            Issue(
                code=code,
                message="Invalid or incompatible model reference",
                pointer=pointer,
                entity_ids=(entity,),
                stage="reference",
            )
        )

    all_ids: set[str] = set()
    for collection in (
        "nodes",
        "materials",
        "sections",
        "elements",
        "constraints",
        "load_patterns",
        "loads",
        "load_cases",
        "load_combinations",
        "mass_sources",
        "functions",
        "groups",
    ):
        for i, item in enumerate(getattr(model, collection)):
            if item.id in all_ids:
                fail(f"/{collection}/{i}/id", item.id, "DUPLICATE_ID")
            all_ids.add(item.id)
    nodes = {item.id for item in model.nodes}
    materials = {item.id for item in model.materials}
    sections = {item.id: item for item in model.sections}
    elements = {item.id: item for item in model.elements}
    patterns = {item.id for item in model.load_patterns}
    cases = {item.id: item for item in model.load_cases}
    sources = {item.id for item in model.mass_sources}
    functions = {item.id: item for item in model.functions}
    for i, item_section in enumerate(model.sections):
        if item_section.material_id not in materials:
            fail(f"/sections/{i}/material_id", item_section.material_id)
    for i, element in enumerate(model.elements):
        for j, node in enumerate(element.node_ids):
            if node not in nodes:
                fail(f"/elements/{i}/node_ids/{j}", node)
        if len(set(element.node_ids)) != len(element.node_ids):
            fail(f"/elements/{i}/node_ids", element.id, "DUPLICATE_CONNECTIVITY")
        section = sections.get(element.section_id)
        if section is None or section.kind != element.kind:
            fail(f"/elements/{i}/section_id", element.section_id)
        elif isinstance(element, Surface) and section.kind == "surface":
            if section.behavior != element.formulation:
                fail(f"/elements/{i}/formulation", element.id, "SECTION_KIND_MISMATCH")
        if isinstance(element, (Truss2D, Frame2D)) and model.dimension != 2:
            fail(f"/elements/{i}/kind", element.id, "DIMENSION_MISMATCH")
        if isinstance(element, Frame3D) and model.dimension != 3:
            fail(f"/elements/{i}/kind", element.id, "DIMENSION_MISMATCH")
    for i, support in enumerate(model.supports):
        if support.node_id not in nodes:
            fail(f"/supports/{i}/node_id", support.node_id)
        if len(set(support.fixed_dofs)) != len(support.fixed_dofs):
            fail(f"/supports/{i}/fixed_dofs", support.node_id, "DUPLICATE_DOF")
    for i, constraint in enumerate(model.constraints):
        for j, node in enumerate(constraint.node_ids):
            if node not in nodes:
                fail(f"/constraints/{i}/node_ids/{j}", node)
    for i, load in enumerate(model.loads):
        if load.pattern_id not in patterns:
            fail(f"/loads/{i}/pattern_id", load.pattern_id)
        if isinstance(load, NodalLoad):
            valid_target = load.target_id in nodes
        else:
            target = elements.get(load.target_id)
            valid_target = target is not None and (
                load.kind == "uniform_frame"
                and isinstance(target, (Truss2D, Frame2D, Frame3D))
                or load.kind
                in {"body_force", "surface_traction", "edge_traction", "normal_pressure"}
                and isinstance(target, Surface)
            )
            if load.kind == "body_force" and model.dimension != 2:
                valid_target = False
            if load.kind in {"surface_traction", "normal_pressure"} and model.dimension != 3:
                valid_target = False
            if isinstance(load, EdgeTractionLoad):
                valid_target = (
                    model.dimension == 2
                    and isinstance(target, Surface)
                    and target.formulation in {"plane-stress", "plane-strain"}
                )
                if isinstance(target, Surface) and load.edge >= len(target.node_ids):
                    fail(f"/loads/{i}/edge", load.id, "INVALID_EDGE_INDEX")
        if not valid_target:
            fail(f"/loads/{i}/target_id", load.target_id)
    for i, case in enumerate(model.load_cases):
        if isinstance(case, StaticCase):
            for j, factor in enumerate(case.patterns):
                if factor.pattern_id not in patterns:
                    fail(f"/load_cases/{i}/patterns/{j}/pattern_id", factor.pattern_id)
        elif isinstance(case, ModalCase):
            if case.mass_source_id not in sources:
                fail(f"/load_cases/{i}/mass_source_id", case.mass_source_id)
        elif isinstance(case, (SpectrumCase, TimeHistoryCase)):
            if not isinstance(cases.get(case.modal_case_id), ModalCase):
                fail(f"/load_cases/{i}/modal_case_id", case.modal_case_id)
            for j, excitation in enumerate(case.excitations):
                fn = functions.get(excitation.function_id)
                expected = "response_spectrum" if isinstance(case, SpectrumCase) else "time_history"
                if fn is None or fn.kind != expected:
                    fail(f"/load_cases/{i}/excitations/{j}/function_id", excitation.function_id)
    for i, source in enumerate(model.mass_sources):
        for j, factor in enumerate(source.patterns):
            if factor.pattern_id not in patterns:
                fail(f"/mass_sources/{i}/patterns/{j}/pattern_id", factor.pattern_id)
    combination_ids = {combo.id for combo in model.load_combinations}
    for i, combo in enumerate(model.load_combinations):
        for j, case_factor in enumerate(combo.cases):
            if case_factor.case_id not in cases and case_factor.case_id not in combination_ids:
                fail(f"/load_combinations/{i}/cases/{j}/case_id", case_factor.case_id)
    for i, group in enumerate(model.groups):
        for j, entity in enumerate(group.entity_ids):
            if entity not in nodes | elements.keys():
                fail(f"/groups/{i}/entity_ids/{j}", entity)
    return tuple(issues)
