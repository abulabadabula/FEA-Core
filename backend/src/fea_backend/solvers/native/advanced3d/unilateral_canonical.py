"""Explicit axial-only idealization of frozen EB geometry, preserving every source DOF."""

import json
from typing import Any

import numpy as np

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import contract_hash
from fea_backend.domain.unilateral import (
    AxialCase, AxialLoad, AxialMember, AxialNode, CanonicalAxialSettings, UnilateralInput,
)
from fea_backend.domain.unilateral_results import (
    AxialMemberState, CanonicalAxialCaseResult, CanonicalAxialReceipt,
)
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel, dependency, source_hash
from fea_backend.solvers.native.advanced3d.unilateral import solve_unilateral
from fea_backend.solvers.native.kernel import _case_factors

TRANSLATIONS = ("UX", "UY", "UZ")
ALL_DOFS = TRANSLATIONS + ("RX", "RY", "RZ")


def freeze_canonical_axial(
    model: AnalysisModel, settings: CanonicalAxialSettings, *, cancelled: Any = None,
) -> UnilateralInput:
    """No stiffness assembly here. Compiler supplies SI properties and nodal-load mapping.

    Every source rotational DOF must already be explicitly restrained at zero.
    No free DOF, original element, load or restraint is deleted to gain stability.
    """
    settings = CanonicalAxialSettings.model_validate(settings.model_dump(mode="json"))
    check_cancel(cancelled)
    try:
        source = CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"])
    except (ValueError, KeyError, TypeError) as exc:
        raise BackendError("UNILATERAL_SOURCE_INVALID", "Frozen canonical snapshot is required") from exc
    if source.dimension != 3 or source.constraints or any(
        r is not None for r in (model.body_reduction, model.equal_reduction, model.diaphragm_reduction)
    ):
        raise BackendError("UNILATERAL_CONSTRAINT_UNSUPPORTED", "Only global fixed supports without MPC are supported")
    if not 2 <= len(model.nodes) <= 200 or not 1 <= len(model.elements) <= 1000:
        raise BackendError("UNILATERAL_RESOURCE_LIMIT", "Axial profile permits2–200 nodes/1–1000 members")
    original_nodes = {n.id: n.coordinates for n in source.nodes}
    if len(original_nodes) != len(model.nodes) or any(original_nodes.get(n.source_id) != n.coordinates for n in model.nodes):
        raise BackendError("UNILATERAL_SOURCE_INVALID", "Generated/relocated nodes are unsupported")
    entries = {(e.node_id, e.dof): e for e in model.dof_map.entries}
    if (set(entries) != {(node.source_id, dof) for node in model.nodes for dof in ALL_DOFS}
            or any(e.index != i for i, e in enumerate(model.dof_map.entries))):
        raise BackendError("UNILATERAL_DOF_UNSUPPORTED", "Complete original source DOF mapping required")
    for node in model.nodes:
        for dof in ALL_DOFS:
            value = entries[node.source_id, dof].prescribed_value
            if value is not None and value != 0:
                raise BackendError("UNILATERAL_MOVEMENT_UNSUPPORTED", "Nonzero prescribed movements are unsupported", node.source_id)
            if dof.startswith("R") and value != 0:
                raise BackendError("UNILATERAL_FREE_ROTATION", "Explicit zero restraints on RX/RY/RZ are required", node.source_id)
    if model.spatial_reduction is not None and (
        any(e.kind != "support" for e in model.spatial_reduction.equations) or any(model.spatial_reduction.offsets)
    ):
        raise BackendError("UNILATERAL_CONSTRAINT_UNSUPPORTED", "MPC transformations are unsupported")
    assignments = {a.element_id: a.behavior for a in settings.assignments}
    originals = {e.id: e for e in source.elements}
    if (set(assignments) != set(originals) or len(model.elements) != len(originals)
            or {e.source_id for e in model.elements} != set(originals)):
        raise BackendError("UNILATERAL_ASSIGNMENT_COVERAGE", "Explicit behavior is required for every original source member")
    materials = {m.id: m for m in model.materials}
    members = []
    for element in model.elements:
        check_cancel(cancelled)
        original = originals[element.source_id]
        if (element.kind != "frame3d" or element.formulation != "euler_bernoulli"
                or original.kind != "frame3d" or element.section.kind != "frame3d"
                or element.rigid_ends is not None or element.stiffness_modifiers is not None
                or original.end_geometry is not None or original.stiffness_modifiers is not None
                or element.releases_i or element.releases_j):
            raise BackendError("UNILATERAL_MEMBER_UNSUPPORTED", "Unreleased EB source geometry without offsets/modifiers is required", element.source_id)
        node_i, node_j = (model.nodes[i].source_id for i in element.node_indices)
        if (node_i, node_j) != original.node_ids:
            raise BackendError("UNILATERAL_SOURCE_INVALID", "Source connectivity differs", element.source_id)
        EA = materials[element.section.material_id].E * element.section.A
        if not np.isfinite(EA) or EA <= 0:
            raise BackendError("UNILATERAL_RIGIDITY_INVALID", "Finite positive source E*A is required", element.source_id)
        members.append(AxialMember(id=element.source_id, node_i=node_i, node_j=node_j,
            axial_rigidity_n=EA, behavior=assignments[element.source_id]))
    # Reuse only load-coefficient expansion; nonlinear responses are never combined.
    case_ids, factors = _case_factors(model, settings.case_ids)
    pattern_indices = {p.id: i for i, p in enumerate(model.patterns)}
    used = {p.id for i, p in enumerate(model.patterns) if np.any(factors[i] != 0)}
    if any(p.id in used and p.self_weight_multiplier != 0 for p in model.patterns):
        raise BackendError("UNILATERAL_SELF_WEIGHT_UNSUPPORTED", "Active self-weight is unsupported; explicit nodal force patterns are required")
    if any(load.pattern_id in used and load.kind != "nodal" for load in model.loads):
        raise BackendError("UNILATERAL_MEMBER_LOAD_UNSUPPORTED", "Selected member/body/surface loads are unsupported")
    node_indices = {n.source_id: i for i, n in enumerate(model.nodes)}
    loads = np.zeros((len(model.nodes), 3, len(case_ids)))
    for load in model.loads:
        if load.pattern_id not in used:
            continue
        check_cancel(cancelled)
        for index, value in load.nodal_values:
            entry = model.dof_map.entries[index]
            if entry.dof.startswith("R"):
                if value != 0:
                    raise BackendError("UNILATERAL_MOMENT_UNSUPPORTED", "Only explicit nodal forces are supported", load.source_id)
                continue
            loads[node_indices[entry.node_id], TRANSLATIONS.index(entry.dof)] += value * factors[pattern_indices[load.pattern_id]]
    if not np.isfinite(loads).all():
        raise BackendError("UNILATERAL_LOAD_NONFINITE", "Resolved nodal forces are nonfinite")
    definition = UnilateralInput(
        nodes=tuple(AxialNode(id=n.source_id, coordinates_m=n.coordinates,
            restrained=tuple(entries[n.source_id, d].prescribed_value is not None for d in TRANSLATIONS)) for n in model.nodes),
        members=tuple(members), cases=tuple(AxialCase(id=case, loads=tuple(
            AxialLoad(node_id=node.source_id, force_n=tuple(float(v) for v in loads[i, :, column]))
            for i, node in enumerate(model.nodes) if np.any(loads[i, :, column] != 0)
        )) for column, case in enumerate(case_ids)), max_iterations=settings.max_iterations,
        force_tolerance_n=settings.force_tolerance_n, extension_tolerance_m=settings.extension_tolerance_m,
    )
    check_cancel(cancelled)
    return definition


def run_canonical_unilateral(model: AnalysisModel, settings: CanonicalAxialSettings,
                            *, cancelled: Any = None) -> CanonicalAxialReceipt:
    from fea_backend.postprocessing.unilateral_quality import verify_unilateral

    settings = CanonicalAxialSettings.model_validate(settings.model_dump(mode="json"))
    runtime = source_hash()
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        definition = freeze_canonical_axial(model, settings, cancelled=cancelled)
        raw = solve_unilateral(definition, cancelled=cancelled)
        quality = verify_unilateral(definition, raw, cancelled=cancelled)
        node_indices = {node.id: i for i, node in enumerate(definition.nodes)}
        cases = []
        for result in raw["results"]:
            displacement, reactions = [], []
            for entry in model.dof_map.entries:
                if entry.dof.startswith("R"):
                    displacement.append(0.0); reactions.append(0.0)
                else:
                    node, direction = node_indices[entry.node_id], TRANSLATIONS.index(entry.dof)
                    displacement.append(result["displacements_m"][node][direction])
                    reactions.append(result["support_reactions_n"][node][direction])
            cases.append(CanonicalAxialCaseResult(case_id=result["case_id"],
                displacements=tuple(displacement), support_actions=tuple(reactions),
                members=tuple(AxialMemberState(element_id=m.id, behavior=m.behavior,
                    active=result["member_active"][i], extension_m=result["member_extensions_m"][i],
                    axial_force_n=result["member_forces_n"][i]) for i, m in enumerate(definition.members)),
                history=tuple(result["history"])))
    check_cancel(cancelled)
    if runtime != source_hash():
        raise BackendError("RUNTIME_SOURCE_CHANGED", "Source changed during canonical axial execution")
    return CanonicalAxialReceipt(revision_id=model.revision_id, compiled_hash=model.compiled_hash,
        dependency_hash=dependency(model, settings), axial_input_hash=contract_hash(definition),
        runtime_source_hash=runtime, settings=settings,
        dof_keys=tuple((e.node_id, e.dof) for e in model.dof_map.entries),
        member_ids=tuple(m.id for m in definition.members), results=tuple(cases), quality=quality)
