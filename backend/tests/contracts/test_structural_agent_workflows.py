"""Playback evals and bounded workflow regressions. No provider credentials or network."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from fea_backend.application.agent.contracts import AgentContext, AgentEgressPolicy, AgentTurn
from fea_backend.application.agent.orchestrator import run
from fea_backend.application.agent.playbooks import execute
from fea_backend.application.agent.provider import RoutingProvider
from fea_backend.application.agent.tools import TOOLS, Workspace
from fea_backend.application.result_queries.indexed import project as project_row
from fea_backend.domain.contracts import ResultField
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import Pattern, PatternFactor, StaticCase, Support
from fea_backend.domain.results import ResultSummary
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from tests.contracts.test_structural_agent import saved_revision


@pytest.fixture
def workspace():
    project, result_id, job_id = uuid4(), uuid4(), uuid4()
    revision = saved_revision(3)
    model = revision.canonical_model.model_copy(
        update={
            "supports": (Support(node_id="node:1", fixed_dofs=("UX", "UY", "UZ")),),
            "load_patterns": (Pattern(id="G", name="Private pattern", self_weight_multiplier=0),),
            "load_cases": (
                StaticCase(
                    id="G1",
                    kind="linear_static",
                    patterns=(PatternFactor(pattern_id="G", factor=1),),
                ),
            ),
        }
    )
    revision = revision.model_copy(update={"canonical_model": model})
    head = revision.metadata
    context = AgentContext(
        projectId=project,
        workspace="fea3d",
        viewInstance="fixture",
        modelId=head.model_id,
        branchId=head.branch_id,
        revisionId=head.revision_id,
        editGeneration=0,
        selected=("node:1",),
        caseId="G1",
        resultId=result_id,
        jobId=job_id,
        dirty=False,
        stage="postprocessing",
        supportedUiActions=(),
    )
    identity = AuthenticatedIdentity(
        principal_id=uuid4(), kind="local", expires_at=datetime.now(UTC) + timedelta(minutes=5)
    )
    summary = ResultSummary(field_rows=1, case_ids=("G1",), extrema=())
    result = PublishedResult.model_construct(
        result_id=result_id,
        revision_id=head.revision_id,
        quality="passed",
        header=SimpleNamespace(normalization=SimpleNamespace(summary=summary)),
    )
    reaction = ResultField(
        field="support_force",
        unit="N",
        location="support",
        coordinate_system="global",
        entity_id="node:1",
        case_id="G1",
        component_names=("FX", "FY", "FZ"),
        availability=(True, True, True),
        components=(-10.0, 12.0, 634_250.0),
    )

    def query(user, scoped_project, ref, filters):
        assert (user, scoped_project, ref) == (identity, project, result_id)
        assert filters.case_ids == ("G1",) and filters.entity_ids == ("node:1",)
        return SimpleNamespace(
            result_id=result_id,
            quality="passed",
            next_cursor=None,
            rows=(project_row(reaction, filters),),
        )

    def get_any(user, scoped_project, ref):
        assert (user, scoped_project, ref) == (identity, project, result_id)
        return result

    def get_job(user, scoped_project, ref):
        assert (user, scoped_project, ref) == (identity, project, job_id)
        return SimpleNamespace(
            job_id=job_id,
            revision_id=head.revision_id,
            kind="analysis",
            state="running",
            phase="solving",
            error_code=None,
        )

    branch = SimpleNamespace(branch_id=head.branch_id, head_revision_id=head.revision_id, version=4)
    return Workspace(
        identity,
        project,
        context,
        revision,
        SimpleNamespace(results=SimpleNamespace(get_any=get_any), query=query),
        None,
        SimpleNamespace(branches=lambda *_: (branch,)),
        SimpleNamespace(get=get_job),
    )


@dataclass(frozen=True)
class Replay:
    tool: str
    args: dict
    expected: str
    english: str
    chinese: str


CASES = (
    Replay(
        "read_model_summary", {}, "evidence", "How many model nodes are there?", "模型有几个节点？"
    ),
    Replay(
        "read_model_data", {"category": "elements"}, "evidence", "List the members.", "列出构件。"
    ),
    Replay(
        "read_model_data", {"category": "sections"}, "evidence", "List the sections.", "列出截面。"
    ),
    Replay(
        "read_model_data",
        {"category": "materials"},
        "evidence",
        "What materials exist?",
        "有哪些材料？",
    ),
    Replay(
        "read_model_data", {"category": "loads"}, "evidence", "Show assigned loads.", "显示荷载。"
    ),
    Replay(
        "read_model_data",
        {"category": "supports"},
        "evidence",
        "Show the restraints.",
        "显示支座约束。",
    ),
    Replay("check_model_topology", {}, "evidence", "Any disconnected nodes?", "有没有孤立节点？"),
    Replay(
        "read_result_summary",
        {},
        "evidence",
        "What result cases are published?",
        "有哪些已发布工况？",
    ),
    Replay(
        "read_result_values",
        {"field": "support_force", "component": "FY"},
        "evidence",
        "Show the Y reaction.",
        "查询 Y 向反力。",
    ),
    Replay(
        "prefill_pad_footing",
        {},
        "calculator",
        "Take this reaction to Pad Footing.",
        "把该反力带入独立基础。",
    ),
    Replay(
        "review_analysis",
        {"case_number": 1},
        "analysis",
        "Review the first static case.",
        "复核第一个静力工况。",
    ),
    Replay("inspect_analysis_task", {}, "task", "What is the task doing?", "任务运行到哪一步？"),
    Replay(
        "review_revision_restore",
        {},
        "proposal",
        "I want to review restoring a prior revision.",
        "我要预览恢复旧修订。",
    ),
    Replay(
        "read_app_guidance",
        {"topic": "pad_footing"},
        "evidence",
        "What load inputs does Pad Footing expect?",
        "基础工具需要哪些荷载？",
    ),
    Replay(
        "read_app_guidance",
        {"topic": "modal_shapes"},
        "evidence",
        "Do modal shapes show physical deflections?",
        "振型幅值是实际位移吗？",
    ),
    Replay(
        "run_calc",
        {
            "tool_id": "section-properties",
            "inputs": {"shape": "rectangle", "widthMm": 80, "depthMm": 120},
        },
        "calculator",
        "Calculate section properties for an 80 by 120 mm rectangle.",
        "算一下 80×120 mm 矩形的截面属性。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "beam-fea"},
        "calculator",
        "Open a beam calculator.",
        "打开梁计算器。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "fin-plate-connection"},
        "calculator",
        "Open a fin plate check.",
        "打开单板连接计算。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "beam-splice-connection"},
        "calculator",
        "Open a beam splice check.",
        "打开梁拼接计算。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "portal-frame"},
        "calculator",
        "Open a portal frame calculator.",
        "打开门式刚架计算。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "seismic-distribution"},
        "calculator",
        "Help me distribute seismic forces.",
        "打开地震力分配计算。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "timber-screw-connection"},
        "calculator",
        "Open timber screw checks.",
        "打开木结构螺钉连接验算。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "concrete-beam"},
        "calculator",
        "Open reinforced concrete beam design.",
        "打开混凝土梁计算。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "concrete-column"},
        "calculator",
        "Open a concrete column design check.",
        "打开混凝土柱验算。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "differential-settlement"},
        "calculator",
        "Check differential settlement.",
        "打开差异沉降工具。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "raft-slab"},
        "calculator",
        "Open the raft slab tool.",
        "打开筏板计算。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "nzs1170-loads"},
        "calculator",
        "Show the environmental load calculator.",
        "打开环境荷载计算。",
    ),
    Replay(
        "review_analysis", {"analysis": "modal"}, "ask", "Prepare modal analysis.", "准备模态分析。"
    ),
    Replay(
        "review_analysis",
        {"case_number": 8},
        "ask",
        "Prepare static case eight.",
        "准备第八个静力工况。",
    ),
    Replay(
        "run_calc",
        {"tool_id": "section-properties", "inputs": {"shape": "circle", "diameterMm": -20}},
        "ask",
        "What is the section area of a circle with a minus 20 mm diameter?",
        "直径负 20 mm 的圆面积是多少？",
    ),
)


@pytest.mark.parametrize(
    "replay", CASES, ids=[f"{step}-{case.tool}" for step, case in enumerate(CASES)]
)
@pytest.mark.parametrize("language", ["english", "chinese"])
def test_replayed_questions(workspace, replay, language):
    steps = []

    def generate(messages, tools, schema, **options):
        assert getattr(replay, language) == messages[1]["prompt"]
        assert "634250" not in json.dumps(messages) and "Private pattern" not in json.dumps(
            messages
        )
        if messages[-1]["role"] == "user":
            assert replay.tool in {tool["name"] for tool in tools}
            return json.dumps({"kind": "call_tool", "name": replay.tool, "args": replay.args})
        if "evidence" not in messages[-1]:
            assert replay.expected == "ask"
            return json.dumps({"kind": "ask", "answer": "What valid inputs should I use?"})
        return json.dumps(
            {
                "kind": "answer",
                "answer": "Reviewed evidence. Unverified value 73482.125.",
                "evidence": [messages[-1]["evidence"]],
            }
        )

    turn = AgentTurn(clientTurnId=uuid4(), prompt=getattr(replay, language), providerAllowed=True)
    event = run(
        SimpleNamespace(generate=generate),
        workspace,
        TOOLS,
        turn,
        None,
        0,
        0,
        lambda _: None,
        steps.append,
    )
    assert len(steps) == 1 and steps[0].text == replay.tool
    if replay.expected == "ask":
        assert event.kind == "ask" and not event.evidence and not event.cards
    else:
        assert event.evidence and "73482" not in event.text
        if replay.expected == "evidence":
            assert not event.cards
        else:
            assert event.cards[0].kind == replay.expected


def test_footing_workflow_uses_published_axes_and_rejects_combined_loads(workspace):
    turn = AgentTurn(clientTurnId=uuid4(), prompt="Review footing reaction", mode="footing")
    steps, permissions = [], []
    event = execute(workspace, turn, permissions.append, steps.append)
    assert permissions == ["results:read"]
    reaction = event.cards[0].reaction
    assert reaction.forceN == 634_250.0 and reaction.component == "FZ"
    assert event.evidence[0].source == "result"
    case = workspace.revision.canonical_model.load_cases[0]
    factored = case.model_copy(update={"patterns": (PatternFactor(pattern_id="G", factor=1.2),)})
    workspace.revision = workspace.revision.model_copy(
        update={
            "canonical_model": workspace.revision.canonical_model.model_copy(
                update={"load_cases": (factored,)}
            )
        }
    )
    assert execute(workspace, turn, permissions.append, steps.append).kind == "ask"


def test_project_off_blocks_explicit_turn_consent(workspace):
    def forbidden(*args, **kwargs):
        pytest.fail("Policy off must block the provider before any request")

    turn = AgentTurn(clientTurnId=uuid4(), prompt="Private text", providerAllowed=True)
    with pytest.raises(BackendError, match="disabled"):
        run(
            SimpleNamespace(generate=forbidden),
            workspace,
            TOOLS,
            turn,
            None,
            0,
            0,
            lambda _: None,
            lambda _: None,
            AgentEgressPolicy(level="off"),
        )


def test_injected_provider_routing_has_no_fallback_or_extra_call():
    called = []

    def provider(label):
        def generate(messages, tools, schema, **limits):
            called.append((label, limits))
            return label

        return SimpleNamespace(generate=generate)

    routing = RoutingProvider(provider("first"), provider("reasoning"))
    limits = {"timeout": 2, "max_output_tokens": 200}
    assert routing.generate([{"role": "user"}], [], {}, **limits) == "first"
    assert routing.generate([{"role": "tool"}], [], {}, **limits) == "reasoning"
    assert called == [("first", limits), ("reasoning", limits)]


@pytest.mark.parametrize("recovers", [True, False])
@pytest.mark.parametrize("code", ["GEMINI_UPSTREAM_TEMPORARY", "GEMINI_TIMEOUT"])
def test_temporary_gemini_error_retries_once(workspace, monkeypatch, recovers, code):
    calls = []
    elapsed = 0.0
    monkeypatch.setattr(
        "fea_backend.application.agent.orchestrator.time.monotonic", lambda: elapsed
    )
    monkeypatch.setattr("fea_backend.application.agent.orchestrator.time.sleep", lambda _: None)

    def generate(messages, tools, schema, **options):
        nonlocal elapsed
        calls.append(options["timeout"])
        if len(calls) == 1 or not recovers:
            elapsed += options["timeout"]
            raise BackendError(code, "Temporarily unavailable")
        return json.dumps({"kind": "answer", "answer": "Recovered."})

    turn = AgentTurn(clientTurnId=uuid4(), prompt="What does a support do?", providerAllowed=True)
    args = (
        SimpleNamespace(generate=generate),
        workspace,
        TOOLS,
        turn,
        None,
        0,
        0,
        lambda _: None,
        lambda _: None,
    )
    if recovers:
        assert run(*args).text == "Recovered."
    else:
        with pytest.raises(BackendError, match="Temporarily unavailable"):
            run(*args)
    assert calls == [12.0, 12.0]
