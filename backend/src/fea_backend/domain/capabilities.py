"""Whole-model requirement collection and whole-rule matching, without rule union."""

from fea_backend.domain.contracts import AnalysisRequest, CapabilityRule
from fea_backend.domain.models import CanonicalModel, Frame2D, Frame3D
from fea_backend.domain.planning import PlanSettings, Requirements


def collect_requirements(
    model: CanonicalModel, request: AnalysisRequest, settings: PlanSettings
) -> Requirements:
    constraints = {f"mpc:{c.kind}" for c in model.constraints}
    if any(s.fixed_dofs for s in model.supports):
        constraints.add("global_fixed")
    if settings.compiler.prescribed_displacements:
        constraints.add("prescribed_displacement")
    for element in model.elements:
        if isinstance(element, Frame3D) and element.end_geometry is not None:
            constraints.add("mpc:rigid_end_geometry")
        if isinstance(element, (Frame2D, Frame3D)):
            constraints.update(
                f"local_end_release:{d}" for d in element.releases_i + element.releases_j
            )
    loads = {f"{v.kind}:{v.coordinate_system}" for v in model.loads}
    if any(p.self_weight_multiplier != 0 for p in model.load_patterns):
        loads.add("self_weight")
    mass: set[str] = set()
    if settings.modal is not None:
        definition = settings.modal.mass
        mass.add(definition.model)
        if definition.element_self_mass:
            mass.add("element_self_mass")
        if definition.nodal:
            mass.add("nodal_mass")
        if definition.load_patterns:
            mass.add("from_loads")
    for source in model.mass_sources:
        if source.element_self_mass:
            mass.add("element_self_mass")
        if source.from_loads:
            mass.add("from_loads")
        mass.add("mass_source")
    # Include declared features even outside requested cases: never silently remove them.
    analyses = {request.kind} | {c.kind for c in model.load_cases + model.load_combinations}
    return Requirements(
        shell_policy=settings.compiler.shell_policy,
        constraint_policy=settings.compiler.constraint_policy,
        dimension=model.dimension,
        elements=tuple(sorted({f"{e.kind}:{e.formulation}" for e in model.elements})),
        materials=tuple(
            sorted(
                {m.kind for m in model.materials}
                | ({"building_aggregation"} if model.building is not None else set())
                | (
                    {"pier_aggregation"}
                    if model.building is not None and model.building.piers
                    else set()
                )
                | (
                    {"element_stiffness_modifiers"}
                    if any(
                        getattr(e, "stiffness_modifiers", None) is not None for e in model.elements
                    )
                    else set()
                )
            )
        ),
        constraints=tuple(sorted(constraints)),
        loads=tuple(sorted(loads)),
        analyses=tuple(sorted(analyses)),
        mass=tuple(sorted(mass)),
        outputs=tuple(sorted(set(request.output_fields))),
        postprocessing=tuple(
            name
            for name in ("linear_add", "envelope")
            if settings.postprocessing is not None
            and getattr(
                settings.postprocessing, "combinations" if name == "linear_add" else "envelopes"
            )
        ),
    )


def mismatches(required: Requirements, rule: CapabilityRule) -> tuple[str, ...]:
    reasons: list[str] = []
    for name in ("shell", "constraint"):
        policies = getattr(rule, name + "_policies")
        policy = getattr(required, name + "_policy")
        if policies and policy not in policies:
            reasons.append(f"{name}_policy:{policy}")
    reasons.extend(
        "requires_materials:" + name
        for name in rule.requires_materials
        if name not in required.materials
    )
    if rule.requires_any_elements and not set(required.elements) & set(rule.requires_any_elements):
        reasons.append("requires_any_elements:" + "|".join(rule.requires_any_elements))
    if required.dimension != rule.dimension:
        reasons.append(f"dimension:{required.dimension}")
    for field in (
        "elements",
        "materials",
        "constraints",
        "loads",
        "analyses",
        "mass",
        "outputs",
        "postprocessing",
    ):
        supported: tuple[str, ...] = getattr(rule, field)
        wanted: tuple[str, ...] = getattr(required, field)
        reasons.extend(f"{field}:{v}" for v in sorted(set(wanted) - set(supported)))
    return tuple(reasons)
