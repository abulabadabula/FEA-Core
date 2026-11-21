import copy

import pytest
from pydantic import TypeAdapter, ValidationError

from fea_backend.application.model_commands.commands import (
    changes,
    checks,
    execute,
    protected_changes,
)
from fea_backend.application.model_commands.templates import expand, geometry
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.proposals import FrameTemplate, ModelCommand, ProposalRequest
from fea_backend.errors import BackendError


def specification(dimension=2, unit="m"):
    scale = 1000 if unit == "mm" else 1
    return FrameTemplate(
        joint_policy="shared-node-rigid",
        dimension=dimension,
        prefix="grid",
        length_unit=unit,
        spans_x=tuple(v * scale for v in (4.0, 5.0, 6.0)),
        spans_y=(7.0 * scale,) if dimension == 3 else (),
        storey_heights=(3.0 * scale, 4.0 * scale),
        origin=(10.0 * scale, 20.0 * scale, 0.0),
        beam_section_id="sec:1",
        column_section_id="sec:1",
        parameter_source="synthetic explicit input",
    )


@pytest.mark.parametrize("dimension,nodes,frames", [(2, 12, 14), (3, 24, 36)])
def test_two_storey_three_span_template_has_independent_counts_axes_and_units(
    dimension, nodes, frames
):
    a, b = geometry(specification(dimension))
    assert len(a) == nodes and len(b) == frames
    assert {n.coordinates[0] for n in a} == {10.0, 14.0, 19.0, 25.0}
    assert {n.coordinates[1 if dimension == 2 else 2] for n in a} == (
        {20.0, 23.0, 27.0} if dimension == 2 else {0.0, 3.0, 7.0}
    )
    if dimension == 3:
        assert {n.coordinates[1] for n in a} == {20.0, 27.0}
    coordinates = {n.id: n.coordinates for n in a}
    for frame in b:
        delta = tuple(
            v - u
            for u, v in zip(
                coordinates[frame.node_ids[0]], coordinates[frame.node_ids[1]], strict=True
            )
        )
        assert sum(v != 0 for v in delta) == 1 and all(v >= 0 for v in delta)
        assert (
            delta[1 if dimension == 2 else 2] > 0
            if ":column:" in frame.id
            else delta[1 if dimension == 2 else 2] == 0
        )
    assert geometry(specification(dimension, "mm")) == (a, b)


@pytest.mark.parametrize(
    "value",
    [
        {"op": "execute_python", "source": "pass"},
        {"op": "patch", "path": "/tenant_id", "value": "forged"},
        {
            "op": "AddNode",
            "node": {"id": "n", "coordinates": [0.0, 0.0, 0.0]},
            "tenant_id": "forged",
        },
        {"op": "AssignSection", "element_id": "e", "section_id": "s"},
        {
            "op": "SetSupport",
            "node_id": "n",
            "expected": None,
            "support": {"node_id": "other", "fixed_dofs": ["UX"]},
        },
    ],
)
def test_typed_commands_reject_code_system_fields_and_missing_preconditions(value):
    with pytest.raises(ValidationError):
        TypeAdapter(ModelCommand).validate_python(value)


def test_template_update_retains_original_model_loads_properties_and_provenance(cantilever):
    before = CanonicalModel.model_validate(cantilever)
    untouched = copy.deepcopy(before.model_dump())
    candidate = expand(before, specification())
    updated = expand(candidate, specification().model_copy(update={"storey_heights": (4.0, 4.0)}))
    assert before.model_dump() == untouched
    assert candidate.materials == updated.materials == before.materials
    assert candidate.loads == updated.loads == before.loads
    assert candidate.supports == updated.supports == before.supports
    assert len(updated.nodes) == 14 and len(updated.elements) == 15
    assert next(n for n in updated.nodes if n.id == "grid:n:0:0:1").coordinates == (10.0, 24.0, 0.0)
    assert changes(candidate, updated)
    assert updated.metadata["m19_templates"]["grid"]["template_version"] == "orthogonal-frame/1"


def test_moving_supported_node_requires_protected_domain_and_precondition(cantilever):
    before = CanonicalModel.model_validate(cantilever)
    adapter = TypeAdapter(ModelCommand)
    command = adapter.validate_python(
        {
            "op": "MoveNode",
            "node_id": "node:1",
            "expected_coordinates": [0.0, 0.0, 0.0],
            "coordinates": [-1.0, 0.0, 0.0],
        }
    )
    after = execute(before, (command,))
    assert protected_changes(before, changes(before, after)) == ("supports",)
    with pytest.raises(BackendError) as failure:
        execute(after, (command,))
    assert failure.value.code == "COMMAND_PRECONDITION_FAILED"


def test_template_checks_report_declared_level_and_suggest_reviewable_repair(cantilever):
    before = expand(CanonicalModel.model_validate(cantilever), specification())
    command = TypeAdapter(ModelCommand).validate_python(
        {
            "op": "MoveNode",
            "node_id": "grid:n:1:0:1",
            "expected_coordinates": [14.0, 23.0, 0.0],
            "coordinates": [14.0, 23.5, 0.0],
        }
    )
    after = execute(before, (command,))
    issues, repairs = checks(after)
    assert "LAYER_ALIGNMENT_MISMATCH" in {i.code for i in issues}
    assert any(c.op == "MoveNode" and c.node_id == "grid:n:1:0:1" for c in repairs)
    with pytest.raises(BackendError) as failure:
        expand(after, specification())
    assert failure.value.code == "TEMPLATE_BASE_CHANGED"


def test_orphan_repair_is_explicit_and_never_deletes_referenced_node(cantilever):
    before = CanonicalModel.model_validate(cantilever)
    command = TypeAdapter(ModelCommand).validate_python(
        {"op": "AddNode", "node": {"id": "spare", "coordinates": [8.0, 0.0, 0.0]}}
    )
    after = execute(before, (command,))
    issues, repairs = checks(after)
    assert "ORPHAN_NODE" in {i.code for i in issues}
    assert [c.node_id for c in repairs if c.op == "RemoveNode"] == ["spare"]
    assert execute(after, repairs) == before
    bad = TypeAdapter(ModelCommand).validate_python(
        {"op": "RemoveNode", "node_id": "node:1", "expected_coordinates": [0.0, 0.0, 0.0]}
    )
    assert any(i.severity == "error" for i in checks(execute(before, (bad,)))[0])


@pytest.mark.parametrize(
    "change",
    [
        {"spans_y": (2.0,)},
        {"origin": (0.0, 0.0, 1.0)},
        {"spans_x": (0.0,)},
        {"joint_policy": "guess"},
    ],
)
def test_templates_do_not_guess_axes_sizes_or_connections(change):
    with pytest.raises(ValidationError):
        FrameTemplate.model_validate({**specification().model_dump(), **change})


def test_request_cannot_authorize_protected_scope():
    with pytest.raises(ValidationError):
        ProposalRequest.model_validate(
            {
                "base_revision_id": "00000000-0000-0000-0000-000000000001",
                "expected_head_etag": "e",
                "scope": {"protected_domains": []},
                "commands": [
                    {"op": "AddNode", "node": {"id": "n", "coordinates": [0.0, 0.0, 0.0]}}
                ],
            }
        )


def test_restore_request_cannot_also_edit_a_candidate():
    with pytest.raises(ValidationError):
        ProposalRequest.model_validate(
            {
                "base_revision_id": "00000000-0000-0000-0000-000000000001",
                "expected_head_etag": "e",
                "restore_revision_id": "00000000-0000-0000-0000-000000000002",
                "commands": [
                    {"op": "AddNode", "node": {"id": "n", "coordinates": [0.0, 0.0, 0.0]}}
                ],
            }
        )


def test_model_settings_restore_is_a_protected_physical_change(cantilever):
    before = CanonicalModel.model_validate(cantilever)
    after = before.model_copy(update={"gravity": (0.0, -9.81, 0.0)})
    assert protected_changes(before, changes(before, after)) == ("model_settings",)


def test_self_weight_review_does_not_silently_remove_contributions(cantilever):
    data = copy.deepcopy(cantilever)
    data["load_patterns"][0]["self_weight_multiplier"] = 1.0
    data["load_patterns"].append(
        {"id": "weight:2", "name": "Explicit second weight", "self_weight_multiplier": 1.0}
    )
    data["load_cases"][0]["patterns"].append({"pattern_id": "weight:2", "factor": 1.0})
    model = CanonicalModel.model_validate(data)
    frozen = model.model_dump_json()
    issues, _ = checks(model)
    assert "MULTIPLE_SELF_WEIGHT_PATTERNS" in {issue.code for issue in issues}
    assert model.model_dump_json() == frozen


def test_section_reassignment_cannot_bypass_protected_materials(cantilever):
    data = copy.deepcopy(cantilever)
    data["materials"].append({**data["materials"][0], "id": "mat:alternative", "E": 100e9})
    data["sections"].append(
        {**data["sections"][0], "id": "sec:alternative", "material_id": "mat:alternative"}
    )
    before = CanonicalModel.model_validate(data)
    command = TypeAdapter(ModelCommand).validate_python(
        {
            "op": "AssignSection",
            "element_id": "frame:1",
            "expected_section_id": "sec:1",
            "section_id": "sec:alternative",
        }
    )
    after = execute(before, (command,))
    assert protected_changes(before, changes(before, after)) == ("materials",)
