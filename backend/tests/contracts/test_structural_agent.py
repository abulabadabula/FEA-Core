import json
from datetime import UTC, datetime, timedelta
from threading import Event, Thread
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from fea_backend.api.app import create_app
from fea_backend.api.dependencies.security import current_identity
from fea_backend.application.agent import gemini
from fea_backend.application.agent.contracts import AgentContext, AgentTurn
from fea_backend.application.agent.orchestrator import MAX_STEPS, run
from fea_backend.application.agent.provider import response_schema
from fea_backend.application.agent.service import StructuralAgent
from fea_backend.application.agent.tools import TOOLS, Workspace
from fea_backend.config import Settings
from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.publication import RevisionDetail, RevisionMetadata
from fea_backend.domain.results import ResultSummary
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError


def saved_revision(dimension):
    spatial = dimension == 3
    kind = f"frame{dimension}d"
    section = "section:sec-1" if spatial else "section:frame:1"
    model = CanonicalModel.model_validate(
        {
            "dimension": dimension,
            "coordinate_system": {
                "plane": "XYZ" if spatial else "XY",
                "up_axis": "Z" if spatial else "Y",
            },
            "nodes": [{"id": f"node:{i}", "coordinates": [i, 0, 0]} for i in [1, 2]],
            "materials": [{"id": "steel", "E": 200e9}],
            "sections": [
                {
                    "id": section,
                    "kind": kind,
                    "material_id": "steel",
                    "A": 0.004,
                    "Iz": 1e-5,
                    **({"Iy": 1e-6, "J": 1e-7} if spatial else {}),
                }
            ],
            "elements": [
                {
                    "id": "frame:1",
                    "kind": kind,
                    "section_id": section,
                    "node_ids": ["node:1", "node:2"],
                }
            ],
        }
    )
    return RevisionDetail(
        metadata=RevisionMetadata(
            revision_id=uuid4(),
            model_id=uuid4(),
            branch_id=uuid4(),
            base_revision_id=None,
            created_by=uuid4(),
            created_at=datetime.now(UTC),
            source_profile="frontend-fea3d-workspace-v1" if spatial else "frontend-fea2d-v1",
            source_hash="fixture",
            content_hash="fixture",
            schema_version="1",
            canonicalizer_version="1",
        ),
        source_document=json.dumps({"frames": [{"id": 1}]}),
        canonical_model=model,
        library_snapshot={"sections": [{"id": "sec-1", "name": "I-section"}]} if spatial else {},
    )


@pytest.mark.parametrize("dimension", [2, 3])
def test_saved_frame_references_follow_published_sections(dimension):
    spatial = dimension == 3
    (frame,) = StructuralAgent.saved_frames(saved_revision(dimension), ["frame:1", "frame:99"])
    assert frame.endpoints == ("N1", "N2")
    assert frame.sectionName == ("I-section" if spatial else "Custom (saved values)")
    assert frame.sectionId == ("sec-1" if spatial else None)
    assert frame.properties is not None
    assert frame.properties.A == 0.004 and frame.properties.Iz == 1e-5
    assert frame.properties.Iy == (1e-6 if spatial else None)


def test_local_agent_session_and_replay(tmp_path):
    project, owner, tenant = uuid4(), uuid4(), uuid4()
    api_root = f"/api/v1/projects/{project}/agent/sessions"

    def identity(request: Request):
        return AuthenticatedIdentity(
            principal_id=UUID(request.headers.get("x-fixture-user", str(owner))),
            expires_at=datetime.now(UTC) + timedelta(minutes=1),
            kind="local",
        )

    def authorize(user, project_id, action):
        assert action == "model:read"
        return None, ProjectScope(
            tenant_id=tenant,
            principal_id=user.principal_id,
            project_id=project_id,
        )

    settings = Settings(profile="local", database_url=None, data_dir=tmp_path)
    authorization = SimpleNamespace(require=authorize)
    models = SimpleNamespace(authorization=authorization, work=None)

    def build_app():
        app = create_app(settings, authorization=authorization, model_service=models)
        app.dependency_overrides[current_identity] = identity
        return app

    app = build_app()
    calls = []
    entered, finish = Event(), Event()

    class RecordedProvider:
        def generate(self, messages, tools, schema, *, timeout, max_output_tokens):
            request = messages[1]
            calls.append(json.loads(json.dumps(messages)))
            assert 0 < timeout <= 12 and max_output_tokens == 640
            assert all(tool["name"] in TOOLS for tool in tools)
            if messages[-1]["role"] == "tool":
                assert "Section " not in json.dumps(messages)
                assert "0.06" not in json.dumps(messages)
                assert "sec-" not in json.dumps(messages)
                if request["prompt"] == "what are their properties?":
                    assert "[[A.frames.0.properties.A]]" in messages[-1]["references"]
                    return json.dumps(
                        {
                            "kind": "answer",
                            "answer": "Area: [[A.frames.0.properties.A]] m². "
                            "Unsupported: 912.3 m².",
                            "evidence": ["A"],
                            "suggestions": ["Check the member design."],
                        }
                    )
                return json.dumps(
                    {
                        "kind": "answer",
                        "answer": "The first section is [[A.frames.0.sectionName]].",
                        "evidence": ["A"],
                    }
                )
            if request["prompt"] == "what are their properties?" and request["previousFrameCount"]:
                return json.dumps(
                    {
                        "kind": "call_tool",
                        "name": "query_frame_section_properties",
                        "args": {"scope": "previous"},
                    }
                )
            if not request["selectedFrameCount"]:
                return json.dumps(
                    {
                        "kind": "ask",
                        "answer": "Select the frames to inspect.",
                        "missing_inputs": ["Frame selection"],
                    }
                )
            entered.set()
            assert finish.wait(10)
            return json.dumps({"kind": "call_tool", "name": "query_frame_sections", "args": {}})

    app.state.agent.provider = RecordedProvider()
    app.state.agent.journal.path = tmp_path / "agent-test.sqlite"
    with TestClient(app, base_url="http://127.0.0.1") as client:
        create = {"clientRequestId": str(uuid4())}
        session = client.post(api_root, json=create).json()
        assert client.post(api_root, json=create).json() == session
        ref = session["sessionId"]
        path = api_root + "/" + ref
        assert client.get(api_root).json()["items"] == [session]
        assert client.get(path, headers={"x-fixture-user": str(uuid4())}).status_code == 404
        assert client.get(path.replace(str(project), str(uuid4()))).status_code == 404

        for question in ("  WHO are you?  ", "你是谁？"):
            identity_answer = client.post(
                path + "/turns",
                json={"clientTurnId": str(uuid4()), "prompt": question},
            )
            assert identity_answer.status_code == 200
            event = identity_answer.json()["events"][-1]
            assert event["kind"] == "answer"
            assert "FEA-Core" in event["text"]
        assert not calls

        context = {
            "projectId": str(project),
            "workspace": "fea3d",
            "viewInstance": "v1",
            "modelId": None,
            "branchId": None,
            "revisionId": None,
            "editGeneration": 1,
            "selected": [],
            "caseId": None,
            "dirty": True,
            "stage": "preprocessing",
            "supportedUiActions": ["focus"],
        }
        prompt = "这两根梁用的是什么截面？"
        turn = {
            "clientTurnId": str(uuid4()),
            "prompt": prompt,
            "context": context,
            "providerAllowed": True,
        }
        response = client.post(path + "/turns", json=turn)
        assert response.status_code == 200, response.text
        ask = response.json()["events"][-1]
        assert ask["kind"] == "ask" and len(calls) == 1
        cursor = ask["cursor"]

        local_frames = [
            {
                "id": f"frame:{i}",
                "name": f"F{i}",
                "endpoints": [f"N{i}", f"N{i + 1}"],
                "sectionId": f"sec-{i}",
                "sectionName": f"Section {i}",
                "properties": {
                    "A": 0.06 * i,
                    "Iz": 0.00045,
                    "Iy": None,
                    "J": None,
                    "Ay": None,
                    "Az": None,
                },
            }
            for i in range(1, 3)
        ]
        reply = {
            **turn,
            "clientTurnId": str(uuid4()),
            "prompt": "我已选中两根梁。",
            "localFrames": local_frames,
            "context": {**context, "selected": ["frame:2", "frame:1"]},
        }
        decision = {"clientRequestId": str(uuid4()), "actionId": ask["actionId"], "turn": reply}
        replies = []
        worker = Thread(
            target=lambda: replies.append(client.post(path + "/decisions", json=decision))
        )
        worker.start()
        try:
            assert entered.wait(8)
            duplicate = client.post(path + "/decisions", json=decision)
            assert [event["kind"] for event in duplicate.json()["events"]] == ["message"]
        finally:
            finish.set()
            worker.join(10)
        assert replies[0].status_code == 200, replies[0].text
        result = replies[0].json()
        card = result["events"][-1]
        assert card["kind"] == "frames" and card["source"] == "local"
        assert card["frames"] == local_frames[::-1]
        assert client.post(path + "/decisions", json=decision).json() == result
        conflict = {**decision, "turn": {**reply, "prompt": "different"}}
        assert client.post(path + "/decisions", json=conflict).status_code == 409
        assert calls[-1][1]["prior_question"] == prompt
        assert calls[-1][1]["selectedFrameCount"] == 2
        assert [event["kind"] for event in result["events"]] == ["message", "step", "frames"]
        assert card["text"] == "The first section is Section 2."
        assert card["evidence"][0]["source"] == "local"

        body = {
            "clientRequestId": str(uuid4()),
            "actionId": card["actionId"],
            "targetId": "frame:1",
            "status": "shown",
        }
        receipt = client.post(path + "/receipts", json=body)
        assert receipt.status_code == 200
        assert client.post(path + "/receipts", json=body).json() == receipt.json()
        assert (
            client.post(path + "/receipts", json={**body, "targetId": "frame:99"}).status_code
            == 404
        )

    restarted = build_app()
    restarted.state.agent.journal.path = tmp_path / "agent-test.sqlite"
    with TestClient(restarted, base_url="http://127.0.0.1") as client:
        history = client.get(path + f"?after={cursor}").json()
        assert [event["kind"] for event in history["events"]] == [
            "message",
            "step",
            "frames",
            "receipt",
        ]
        assert client.get(path + f"?after={history['cursor']}").json()["events"] == []
        restarted.state.agent.provider = RecordedProvider()
        follow_up = {
            **turn,
            "clientTurnId": str(uuid4()),
            "prompt": "what are their properties?",
            "context": {**context, "selected": []},
        }
        card = client.post(path + "/turns", json=follow_up).json()["events"][-1]
        assert calls[-1][1]["previousFrameCount"] == 2
        assert card["text"] == "Area: 0.12 m². Unsupported: — m²."
        assert card["suggestions"] == ["Check the member design."]
        assert card["showProperties"] is True
        assert [frame["properties"]["A"] for frame in card["frames"]] == [0.12, 0.06]
        stale = {
            **follow_up,
            "clientTurnId": str(uuid4()),
            "context": {**context, "editGeneration": 2},
        }
        result = client.post(path + "/turns", json=stale).json()["events"][-1]
        assert result["kind"] == "ask" and not result["frames"]
        no_config = {**reply, "clientTurnId": str(uuid4())}
        before_disabled = len(calls)
        disabled = {**reply, "clientTurnId": str(uuid4()), "providerAllowed": False}
        denied = client.post(path + "/turns", json=disabled).json()["events"][-1]
        assert denied["errorCode"] == "GEMINI_CONTEXT_REQUIRED" and len(calls) == before_disabled
        restarted.state.agent.provider = gemini.Gemini(None)
        error = client.post(path + "/turns", json=no_config).json()["events"][-1]
        assert error["errorCode"] == "GEMINI_NOT_CONFIGURED"
        manual = {
            **no_config,
            "clientTurnId": str(uuid4()),
            "mode": "sections",
            "providerAllowed": False,
        }
        assert (
            client.post(path + "/turns", json=manual).json()["events"][-1]["frames"]
            == local_frames[::-1]
        )


@pytest.mark.parametrize(
    ("status", "response_body", "error"),
    [
        (
            200,
            {"kind": "call_tool", "name": "query_frame_sections", "args": {"targets": [2, 1]}},
            None,
        ),
        (403, {}, "GEMINI_ACCESS_DENIED"),
        (429, {}, "GEMINI_RATE_LIMITED"),
        (503, {}, "GEMINI_UPSTREAM_TEMPORARY"),
        (0, {}, "GEMINI_TIMEOUT"),
    ],
)
def test_gemini_structured_request(monkeypatch, status, response_body, error):
    sent = []

    class Connection:
        def __init__(self, host, timeout):
            assert host == "generativelanguage.googleapis.com"
            assert timeout == 6

        def connect(self):
            pass

        def request(self, method, url, body, headers):
            sent.append((method, url, json.loads(body), headers))

        def getresponse(self):
            if not status:
                raise TimeoutError
            raw = json.dumps(
                {
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": json.dumps(response_body)},
                        }
                    ]
                }
            ).encode()
            return SimpleNamespace(
                status=status,
                read=lambda size: raw[:size],
                getheader=lambda _: None,
            )

        def close(self):
            pass

    monkeypatch.setattr(gemini, "HTTPSConnection", Connection)
    model = gemini.Gemini("fixture-key")
    messages = [
        {"role": "system", "content": "Fixture instructions"},
        {
            "role": "user",
            "prompt": "De-identified test",
            "workspace": "fea2d",
            "selectedFrameCount": 2,
        },
    ]
    tools = [TOOLS["query_frame_sections"].declaration()]
    schema = response_schema(["query_frame_sections"])

    def generate():
        return model.generate(messages, tools, schema, timeout=6, max_output_tokens=640)

    if error:
        with pytest.raises(BackendError) as exc:
            generate()
        assert exc.value.code == error
    else:
        assert json.loads(generate()) == response_body
    assert len(sent) == 1
    method, url, body, headers = sent[0]
    assert method == "POST" and url == "/v1beta/openai/chat/completions"
    assert headers["Authorization"] == "Bearer fixture-key"
    assert "fixture-key" not in json.dumps(body)
    assert body["model"] == "gemini-3.5-flash-lite"
    assert body["response_format"] == {"type": "json_object"}
    assert body["reasoning_effort"] == "low"
    assert body["max_tokens"] == 640
    assert json.loads(body["messages"][1]["content"]) == {
        "available_tools": tools,
        "conversation": messages[1:],
    }


def test_verified_result_summary_uses_only_the_current_revision_and_keeps_ids_local():
    revision = saved_revision(2)
    project, result_id = uuid4(), uuid4()
    context = AgentContext(
        projectId=project,
        workspace="fea2d",
        viewInstance="fixture-view",
        modelId=revision.metadata.model_id,
        branchId=revision.metadata.branch_id,
        revisionId=revision.metadata.revision_id,
        editGeneration=3,
        selected=(),
        caseId="private_case",
        resultId=result_id,
        dirty=False,
        stage="postprocessing",
        supportedUiActions=(),
    )
    summary = ResultSummary(field_rows=17, case_ids=("private_case",), extrema=())
    result = PublishedResult.model_construct(
        result_id=result_id,
        revision_id=revision.metadata.revision_id,
        header=SimpleNamespace(normalization=SimpleNamespace(summary=summary)),
        quality="passed",
    )

    def get_any(user, scope, ref):
        assert (scope, ref) == (project, result_id)
        return result

    def generate(messages, tools, schema, **options):
        payload = json.dumps(messages)
        assert all(
            secret not in payload for secret in ("private_case", str(result_id), str(project))
        )
        if messages[-1]["role"] == "user":
            return json.dumps({"kind": "call_tool", "name": "read_model_summary", "args": {}})
        if messages[-1]["tool"] == "read_model_summary":
            return json.dumps({"kind": "call_tool", "name": "read_result_summary", "args": {}})
        return json.dumps(
            {
                "kind": "answer",
                "answer": "Case [[B.case_ids.0]] has [[B.field_rows]] field rows.",
                "evidence": ["B", "E"],
            }
        )

    workspace = Workspace(
        None,
        project,
        context,
        revision,
        SimpleNamespace(results=SimpleNamespace(get_any=get_any)),
        None,
    )
    turn = AgentTurn(clientTurnId=uuid4(), prompt="List result cases", providerAllowed=True)
    steps, permissions = [], []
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
    assert [step.text for step in steps] == ["read_model_summary", "read_result_summary"]
    assert permissions == [None, "model:read", None, "results:read", None]
    assert answer.text == "Case private_case has 17 field rows."
    assert len(answer.evidence) == 1
    assert answer.evidence[0].reference == result_id
    assert answer.evidence[0].label == "Calculated"
    workspace.revision = saved_revision(2)
    with pytest.raises(BackendError, match="does not match"):
        workspace.result()


@pytest.mark.parametrize(
    ("tool", "code", "calls"),
    [
        ("run_analysis", "GEMINI_OUTPUT_INVALID", 1),
        ("read_model_summary", "AGENT_BUDGET_EXHAUSTED", MAX_STEPS),
    ],
)
def test_agent_rejects_unknown_tools_and_caps_repeated_calls(tool, code, calls):
    steps = []
    requests = []
    turn = AgentTurn(clientTurnId=uuid4(), prompt="Fixture question", providerAllowed=True)

    def generate(messages, tools, schema, **options):
        requests.append(tools)
        return json.dumps({"kind": "call_tool", "name": tool, "args": {}})

    with pytest.raises(BackendError) as error:
        run(
            SimpleNamespace(generate=generate),
            Workspace(None, uuid4(), None, None, None, None),
            TOOLS,
            turn,
            None,
            0,
            0,
            lambda _: None,
            steps.append,
        )
    assert error.value.code == code
    assert len(requests) == calls
    if calls > 1:
        assert requests[-1] == [] and len(steps) == MAX_STEPS - 1
