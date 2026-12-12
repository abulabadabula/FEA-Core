"""Saved-model range traversal through the Structural Agent, with no provider network."""

import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from fea_backend.application.agent.contracts import AgentContext, AgentEvent, AgentTurn
from fea_backend.application.agent.orchestrator import run
from fea_backend.application.agent.query_scope import ScopeSpec, resolve_scope
from fea_backend.application.agent.tools import TOOLS, Workspace
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from tests.contracts.test_structural_agent import saved_revision

TOOL = "query_load_resultant"
BOUNDS = {"bounds": [{"axis": "X", "lower_m": 0.5, "upper_m": 2.5}]}
FIXTURE = Path(__file__).resolve().parents[2] / "examples/canonical/frame3d-released-udl.json"


def nodal_load(load_id, node, force):
    return {
        "id": load_id,
        "kind": "nodal",
        "target_id": node,
        "pattern_id": "pattern:1",
        "force": [force, 0, 0],
        "moment": [0, 0, 0],
    }


@pytest.fixture
def make_workspace():
    def make(update=None):
        source = json.loads(FIXTURE.read_text(encoding="utf-8"))
        source["nodes"].append({"id": "node:inside", "coordinates": [1.5, 1, 0]})
        source["loads"][0]["value"] = [5000, 0, 0]
        source["loads"] += [
            nodal_load("load:outside", "node:j", -12_000),
            nodal_load("load:inside", "node:inside", -2000),
        ]
        if update:
            update(source)
        revision = saved_revision(3).model_copy(
            update={"canonical_model": CanonicalModel.model_validate(source)}
        )
        head = revision.metadata
        project = uuid4()
        context = AgentContext(
            projectId=project,
            workspace="fea3d",
            viewInstance="fixture",
            modelId=head.model_id,
            branchId=head.branch_id,
            revisionId=head.revision_id,
            editGeneration=0,
            selected=("member:1",),
            caseId=None,
            dirty=False,
            stage="preprocessing",
            supportedUiActions=(),
        )
        return Workspace(None, project, context, revision, None, None)

    return make


@pytest.fixture
def ask_axis_total():
    def ask(workspace, prompt, original=None):
        def generate(*args, **kwargs):
            pytest.fail("An explicit axis total should be computed without calling Gemini")

        turn = AgentTurn(clientTurnId=uuid4(), prompt=prompt, providerAllowed=True)
        steps, permissions = [], []
        answer = run(
            SimpleNamespace(generate=generate), workspace, TOOLS, turn, original,
            0, 0, permissions.append, steps.append,
        )
        assert permissions == ["model:read"]
        if answer.kind == "answer":
            assert [step.text for step in steps] == [TOOL]
            assert steps[0].evidence == answer.evidence
        return answer

    return ask


@pytest.mark.parametrize(
    ("prompt", "text"),
    [
        (
            "what about the total load in x direction?",
            "The global X total applied load is +1000 N for case case:1 in the whole model.",
        ),
        ("X方向的总荷载是多少？", "工况 case:1，全模型的全局 X 向总荷载为 +1000 N。"),
    ],
)
def test_plain_directional_total_returns_computed_answer(
    make_workspace, ask_axis_total, prompt, text
):
    workspace = make_workspace()
    answer = ask_axis_total(workspace, prompt)
    assert answer.text == text
    assert answer.evidence[0].reference == workspace.revision.metadata.revision_id
    assert answer.evidence[0].values["resultant_N"] == pytest.approx(1000)
    assert answer.queryContext.scope == ScopeSpec()


def test_axis_followup_reuses_only_current_revision_scope(make_workspace, ask_axis_total):
    workspace = make_workspace()
    previous = TOOLS[TOOL].execute(workspace, {"direction": "Y", "scope": BOUNDS}).query_context
    workspace.previous_query = previous
    prompt = "what about the total load in x direction?"
    answer = ask_axis_total(workspace, prompt)
    assert answer.queryContext.scope == previous.scope
    assert answer.queryContext.case_id == previous.case_id
    assert answer.evidence[0].values["resultant_N"] == pytest.approx(8000)
    assert "previous query scope" in answer.text

    workspace.previous_query = previous.model_copy(update={"revision_id": uuid4()})
    answer = ask_axis_total(workspace, prompt)
    assert answer.kind == "ask"
    assert "Specify the scope again" in answer.text
    assert not answer.evidence


def test_axis_total_asks_for_case_and_uses_the_reply(make_workspace, ask_axis_total):
    def change(source):
        source["load_cases"].append({**source["load_cases"][0], "id": "case:other"})

    workspace = make_workspace(change)
    original = AgentEvent(
        cursor=1, turnId=uuid4(), kind="message", text="X 向总荷载是多少？", providerAllowed=True,
    )
    question = ask_axis_total(workspace, original.text)
    assert question.kind == "ask"
    assert "请回复工况 ID（case:1, case:other）" in question.text

    answer = ask_axis_total(workspace, "case:other", original)
    assert answer.queryContext.case_id == "case:other"
    assert answer.text == "工况 case:other，全模型的全局 X 向总荷载为 +1000 N。"


def test_axis_total_reports_a_partial_subtotal(make_workspace, ask_axis_total):
    def change(source):
        source["gravity"] = [0, 0, -9.81]
        source["load_patterns"][0]["self_weight_multiplier"] = 1

    answer = ask_axis_total(make_workspace(change), "What is the total load along Z?")
    assert "known load subtotal (partial) is 0 N" in answer.text
    assert "resultant_N" not in answer.evidence[0].values
    assert answer.evidence[0].values["uncovered_count"] == 1


def test_documented_x_load_query_through_agent(make_workspace):
    workspace = make_workspace()
    steps, permissions = [], []

    def generate(messages, tools, schema, **options):
        if messages[-1]["role"] == "user":
            assert TOOL in {tool["name"] for tool in tools}
            return json.dumps(
                {"kind": "call_tool", "name": TOOL, "args": {"direction": "X", "scope": BOUNDS}}
            )
        observation = messages[-1]
        assert observation["tool"] == TOOL
        assert "[[A.resultant_N]]" in observation["references"]
        assert "8000" not in json.dumps(observation)
        assert "node:inside" not in json.dumps(observation)
        return json.dumps(
            {
                "kind": "answer",
                "answer": "Global X force is [[A.resultant_N]] N.",
                "evidence": ["A"],
            }
        )

    turn = AgentTurn(
        clientTurnId=uuid4(),
        prompt="What is the total X load from X=0.5 to 2.5 m?",
        providerAllowed=True,
    )
    answer = run(
        SimpleNamespace(generate=generate),
        workspace,
        TOOLS,
        turn,
        None,
        0,
        0,
        permissions.append,
        steps.append,
    )
    assert [step.text for step in steps] == [TOOL]
    assert permissions == [None, "model:read", None]
    assert float(answer.text.split()[-2]) == pytest.approx(8000)
    evidence = answer.evidence[0]
    assert evidence.reference == workspace.revision.metadata.revision_id
    assert evidence.values["coverage"] == "complete"
    assert evidence.values["clipped_load_count"] == 1
    udl, point = evidence.values["details"]
    assert udl["length_m"] == pytest.approx(2)
    assert udl["force_N"] == pytest.approx(10_000)
    assert point["force_N"] == -2000


def test_scope_reuses_point_filter_and_intersects_selection(make_workspace):
    workspace = make_workspace()
    revision = workspace.saved()
    spec = ScopeSpec.model_validate(BOUNDS)
    scope = resolve_scope(workspace.project, revision, spec)
    reaction_points = [(node.id, node.coordinates) for node in revision.canonical_model.nodes]
    assert [key for key, point in reaction_points if scope.contains_point(key, point)] == [
        "node:inside"
    ]
    assert scope.contains_point("support", (0.5, 0, 0))
    assert scope.clip_segment("member:1", (3, 0, 0), (0, 0, 0)) == pytest.approx((1 / 6, 5 / 6))
    assert scope.clip_segment("member:1", (4, 0, 0), (4, 2, 0)) is None
    with pytest.raises(BackendError, match="current revision"):
        scope.require_revision(workspace.project, uuid4())
    with pytest.raises(BackendError, match="current revision"):
        scope.require_revision(uuid4(), revision.metadata.revision_id)

    args = {"direction": "X", "scope": {**BOUNDS, "use_selection": True}}
    assert TOOLS[TOOL].execute(workspace, args).values["resultant_N"] == pytest.approx(10_000)
    args["scope"] = {"bounds": [*BOUNDS["bounds"], {"axis": "Y", "lower_m": 2, "upper_m": 3}]}
    assert TOOLS[TOOL].execute(workspace, args).values["resultant_N"] == 0
    args["scope"] = {**BOUNDS, "entity_ids": ["node:missing"]}
    with pytest.raises(BackendError, match="absent from the saved model"):
        TOOLS[TOOL].execute(workspace, args)


def test_local_projection_offsets_pattern_factors_and_detail_paging(make_workspace):
    def change(source):
        source["loads"][0].update(value=[5000, 0, 0], coordinate_system="local")
        source["nodes"][1]["coordinates"] = [3, 4, 0]
        source["elements"][0]["end_geometry"] = {
            "offset_i": [0, 1, 0],
            "offset_j": [0, 1, 0],
            "rigid_length_i": 1,
        }
        source["load_cases"][0]["patterns"][0]["factor"] = 2
        source["loads"] += [nodal_load(f"load:extra{i}", "node:inside", 100) for i in range(7)]

    workspace = make_workspace(change)
    args = {"direction": "X", "scope": BOUNDS}
    first = TOOLS[TOOL].execute(workspace, args).values
    second = TOOLS[TOOL].execute(workspace, {**args, "offset": first["next_offset"]}).values
    # Local +x projects by 3/5; the retained length is 10/3 m.
    assert first["resultant_N"] == second["resultant_N"] == pytest.approx(17_400)
    assert len(first["details"]) + len(second["details"]) == first["detail_count"] == 9
    assert second["next_offset"] is None
    # This cut intersects only the shifted centroid line, inside its rigid end.
    cut = {
        "bounds": [
            {"axis": "X", "lower_m": 0.1, "upper_m": 0.5},
            {"axis": "Y", "lower_m": 1, "upper_m": 1.8},
        ]
    }
    assert TOOLS[TOOL].execute(workspace, {**args, "scope": cut}).values[
        "resultant_N"
    ] == pytest.approx(4000)


def test_unhandled_loads_return_only_a_known_subtotal(make_workspace):
    def change(source):
        source["gravity"] = [0, 0, -9.81]
        source["load_patterns"][0]["self_weight_multiplier"] = 1

    workspace = make_workspace(change)
    assert TOOLS[TOOL].execute(workspace, {"direction": "X", "scope": BOUNDS}).values[
        "resultant_N"
    ] == pytest.approx(8000)
    values = TOOLS[TOOL].execute(workspace, {"direction": "Z", "scope": BOUNDS}).values
    assert "resultant_N" not in values
    assert values["known_subtotal_N"] == 0
    assert values["coverage"] == "incomplete"
    assert values["uncovered_count"] == 1
    assert values["details"][-1]["kind"] == "self_weight"


def test_ambiguous_case_and_unspecified_scope_require_input(make_workspace):
    def change(source):
        source["load_cases"].append({**source["load_cases"][0], "id": "case:other"})

    workspace = make_workspace(change)
    args = {"direction": "X", "scope": BOUNDS}
    with pytest.raises(BackendError, match="Choose a saved linear static case"):
        TOOLS[TOOL].execute(workspace, args)
    with pytest.raises(BackendError, match="Invalid arguments"):
        TOOLS[TOOL].execute(workspace, {"direction": "X", "case_id": "case:other"})
    values = TOOLS[TOOL].execute(workspace, {**args, "case_id": "case:other"}).values
    assert values["resultant_N"] == pytest.approx(8000)
