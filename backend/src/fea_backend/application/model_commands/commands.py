"""Copy-on-edit execution with exact preconditions and full final reference validation."""

import json
from typing import Any, cast

from pydantic import ValidationError

from fea_backend.application.model_commands.templates import geometry
from fea_backend.domain.models import CanonicalModel, Issue, StaticCase
from fea_backend.domain.proposals import (
    AddFrame,
    AddNode,
    AssignSection,
    CreateLoadCase,
    EntityChange,
    FrameTemplate,
    ModelCommand,
    MoveNode,
    RemoveNode,
    SetSupport,
)
from fea_backend.domain.validation import reference_issues
from fea_backend.errors import BackendError

COLLECTIONS = (
    "nodes",
    "elements",
    "materials",
    "sections",
    "supports",
    "constraints",
    "load_patterns",
    "loads",
    "load_cases",
    "load_combinations",
    "mass_sources",
    "functions",
    "groups",
)
PROTECTED = frozenset(
    {
        "supports",
        "constraints",
        "materials",
        "loads",
        "load_patterns",
        "load_cases",
        "load_combinations",
        "mass_sources",
        "functions",
        "model_settings",
    }
)


def execute(model: CanonicalModel, commands: tuple[ModelCommand, ...]) -> CanonicalModel:
    data: dict[str, Any] = json.loads(model.model_dump_json())

    def find(domain: str, key: str, identifier: str) -> dict[str, Any]:
        matches = [item for item in data[domain] if item[key] == identifier]
        if len(matches) != 1:
            raise BackendError("COMMAND_TARGET_INVALID", "Exactly one existing target required")
        return cast(dict[str, Any], matches[0])

    def add(domain: str, value: dict[str, Any]) -> None:
        # Canonical IDs are global across collections, not just within this domain.
        if any(item.get("id") == value["id"] for name in COLLECTIONS for item in data[name]):
            raise BackendError("COMMAND_ID_EXISTS", "Entity identifier already exists")
        data[domain].append(value)

    for command in commands:
        if isinstance(command, AddNode):
            add("nodes", command.node.model_dump(mode="json"))
        elif isinstance(command, AddFrame):
            add("elements", command.frame.model_dump(mode="json"))
        elif isinstance(command, AssignSection):
            item = find("elements", "id", command.element_id)
            if item["section_id"] != command.expected_section_id:
                raise BackendError("COMMAND_PRECONDITION_FAILED", "Section assignment changed")
            item["section_id"] = command.section_id
        elif isinstance(command, SetSupport):
            old = [s for s in data["supports"] if s["node_id"] == command.node_id]
            expected = command.expected.model_dump(mode="json") if command.expected else None
            if old != ([] if expected is None else [expected]):
                raise BackendError("COMMAND_PRECONDITION_FAILED", "Support changed")
            data["supports"] = [s for s in data["supports"] if s["node_id"] != command.node_id]
            if command.support:
                data["supports"].append(command.support.model_dump(mode="json"))
        elif isinstance(command, CreateLoadCase):
            add("load_cases", command.case.model_dump(mode="json"))
        elif isinstance(command, (MoveNode, RemoveNode)):
            item = find("nodes", "id", command.node_id)
            if tuple(item["coordinates"]) != command.expected_coordinates:
                raise BackendError("COMMAND_PRECONDITION_FAILED", "Node coordinates changed")
            if isinstance(command, RemoveNode):
                data["nodes"].remove(item)
            else:
                item["coordinates"] = list(command.coordinates)
    try:
        return CanonicalModel.model_validate(data)
    except ValidationError:
        raise BackendError(
            "COMMAND_INPUT_INVALID", "Commands violate the canonical schema"
        ) from None


def changes(before: CanonicalModel, after: CanonicalModel) -> tuple[EntityChange, ...]:
    result = []
    for domain in COLLECTIONS:
        key = "node_id" if domain == "supports" else "id"
        left = {getattr(v, key): v.model_dump(mode="json") for v in getattr(before, domain)}
        right = {getattr(v, key): v.model_dump(mode="json") for v in getattr(after, domain)}
        for identifier in sorted(left.keys() | right.keys()):
            if left.get(identifier) != right.get(identifier):
                result.append(
                    EntityChange(
                        domain=domain,
                        entity_id=identifier,
                        before=left.get(identifier),
                        after=right.get(identifier),
                    )
                )
    if before.metadata != after.metadata:
        result.append(
            EntityChange(
                domain="metadata",
                entity_id="metadata",
                before=before.metadata,
                after=after.metadata,
            )
        )
    left_settings, right_settings = before.model_dump(mode="json"), after.model_dump(mode="json")
    for name in ("dimension", "coordinate_system", "gravity", "units", "schema_version"):
        if left_settings[name] != right_settings[name]:
            result.append(
                EntityChange(
                    domain="model_settings",
                    entity_id=name,
                    before=left_settings[name],
                    after=right_settings[name],
                )
            )
    return tuple(result)


def protected_changes(before: CanonicalModel, diff: tuple[EntityChange, ...]) -> tuple[str, ...]:
    domains = {item.domain for item in diff} & PROTECTED
    materials = {section.id: section.material_id for section in before.sections}
    updated_materials = dict(materials)
    for item in diff:
        if item.domain == "sections" and isinstance(item.after, dict):
            updated_materials[item.entity_id] = str(item.after["material_id"])
            if (
                isinstance(item.before, dict)
                and item.before["material_id"] != item.after["material_id"]
            ):
                domains.add("materials")
    for item in diff:
        if (
            item.domain == "elements"
            and isinstance(item.before, dict)
            and isinstance(item.after, dict)
        ):
            if materials.get(str(item.before["section_id"])) != updated_materials.get(
                str(item.after["section_id"])
            ):
                domains.add("materials")
    moved = {item.entity_id for item in diff if item.domain == "nodes" and item.before is not None}
    if any(s.node_id in moved for s in before.supports):
        domains.add("supports")
    if any(set(c.node_ids) & moved for c in before.constraints):
        domains.add("constraints")
    if any(load.target_id in moved for load in before.loads):
        domains.add("loads")
    loaded_elements = {load.target_id for load in before.loads}
    if any(
        element.id in loaded_elements and moved.intersection(element.node_ids)
        for element in before.elements
    ):
        # Geometry changes the edge length/volume over which load density is integrated.
        domains.add("loads")
    return tuple(sorted(domains))


def checks(model: CanonicalModel) -> tuple[tuple[Issue, ...], tuple[ModelCommand, ...]]:
    issues = list(reference_issues(model))
    coordinates: dict[tuple[float, float, float], str] = {}
    used = {node for element in model.elements for node in element.node_ids}
    used |= {s.node_id for s in model.supports}
    used |= {node for c in model.constraints for node in c.node_ids}
    used |= {load.target_id for load in model.loads}
    used |= {node for group in model.groups for node in group.entity_ids}
    repairs: list[ModelCommand] = []
    for node in model.nodes:
        if node.coordinates in coordinates:
            issues.append(
                Issue(
                    code="DUPLICATE_NODE_COORDINATES",
                    message="Coincident IDs require review; no automatic merge",
                    entity_ids=(coordinates[node.coordinates], node.id),
                    stage="geometry",
                    severity="warning",
                )
            )
        coordinates[node.coordinates] = node.id
        if node.id not in used:
            issues.append(
                Issue(
                    code="ORPHAN_NODE",
                    message="Unreferenced node; explicit removal may be proposed",
                    entity_ids=(node.id,),
                    stage="geometry",
                    severity="warning",
                )
            )
            repairs.append(
                RemoveNode(op="RemoveNode", node_id=node.id, expected_coordinates=node.coordinates)
            )
    if not model.supports:
        issues.append(
            Issue(
                code="SUPPORTS_UNSPECIFIED",
                message="No supports supplied; geometry is not analysis ready",
                stage="physical",
                severity="warning",
            )
        )
    patterns = {p.id: p for p in model.load_patterns}
    for case in model.load_cases:
        if (
            isinstance(case, StaticCase)
            and sum(
                factor.factor != 0 and patterns[factor.pattern_id].self_weight_multiplier != 0
                for factor in case.patterns
                if factor.pattern_id in patterns
            )
            > 1
        ):
            issues.append(
                Issue(
                    code="MULTIPLE_SELF_WEIGHT_PATTERNS",
                    message="Multiple self-weight contributions require review; none removed",
                    stage="physical",
                    entity_ids=(case.id,),
                    severity="warning",
                )
            )
    records = model.metadata.get("m19_templates", {})
    if isinstance(records, dict):
        actual = {node.id: node for node in model.nodes}
        for record in records.values():
            try:
                spec = FrameTemplate.model_validate(record)
                expected, _ = geometry(spec)
            except ValidationError:
                issues.append(
                    Issue(
                        code="TEMPLATE_PROVENANCE_INVALID",
                        message="Invalid template provenance",
                        stage="input",
                    )
                )
                continue
            axis = 1 if spec.dimension == 2 else 2
            for node in expected:
                current = actual.get(node.id)
                if current is not None and current.coordinates[axis] != node.coordinates[axis]:
                    issues.append(
                        Issue(
                            code="LAYER_ALIGNMENT_MISMATCH",
                            message="Node differs from explicitly recorded template level",
                            entity_ids=(node.id,),
                            stage="geometry",
                            severity="warning",
                        )
                    )
                    repaired_coordinates = list(current.coordinates)
                    repaired_coordinates[axis] = node.coordinates[axis]
                    repairs.append(
                        MoveNode(
                            op="MoveNode",
                            node_id=node.id,
                            expected_coordinates=current.coordinates,
                            coordinates=(
                                repaired_coordinates[0],
                                repaired_coordinates[1],
                                repaired_coordinates[2],
                            ),
                        )
                    )
    return tuple(issues), tuple(repairs)
