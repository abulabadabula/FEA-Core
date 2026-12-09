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
from fea_backend.application.agent.contracts import AgentTool, AgentToolArgs
from fea_backend.application.agent.service import StructuralAgent
from fea_backend.config import Settings
from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.publication import RevisionDetail, RevisionMetadata
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError


@pytest.mark.parametrize("dimension", [2, 3])
def test_saved_frame_references_follow_published_sections(dimension):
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
    revision = RevisionDetail(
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
    (frame,) = StructuralAgent.saved_frames(revision, ["frame:1", "frame:99"])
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

    def classify(prompt, workspace, count, previous_count):
        calls.append((prompt, workspace, count, previous_count))
        if prompt == "what are their properties?":
            return AgentTool(
                kind="call_tool",
                name="query_frame_section_properties",
                args=AgentToolArgs(scope="previous"),
            )
        entered.set()
        assert finish.wait(10)
        return AgentTool(kind="call_tool", name="query_frame_sections", args=AgentToolArgs())

    app.state.agent.classify = classify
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
        assert ask["kind"] == "ask" and calls == []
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
        assert calls == [(f"原问题：{prompt}\n用户澄清：我已选中两根梁。", "fea3d", 2, 0)]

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
        assert [event["kind"] for event in history["events"]] == ["message", "frames", "receipt"]
        assert client.get(path + f"?after={history['cursor']}").json()["events"] == []
        restarted.state.agent.classify = classify
        follow_up = {
            **turn,
            "clientTurnId": str(uuid4()),
            "prompt": "what are their properties?",
            "context": {**context, "selected": []},
        }
        card = client.post(path + "/turns", json=follow_up).json()["events"][-1]
        assert calls[-1] == ("what are their properties?", "fea3d", 0, 2)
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
        restarted.state.agent.classify = gemini.Gemini(None).classify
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
        (200, {"kind": "call_tool", "name": "run_analysis", "args": {}}, "GEMINI_OUTPUT_INVALID"),
        (
            200,
            {"kind": "call_tool", "name": "query_frame_sections", "args": {"targets": [True]}},
            "GEMINI_OUTPUT_INVALID",
        ),
        (403, {}, "GEMINI_ACCESS_DENIED"),
        (429, {}, "GEMINI_RATE_LIMITED"),
        (0, {}, "GEMINI_TIMEOUT"),
    ],
)
def test_gemini_structured_request(monkeypatch, status, response_body, error):
    sent = []

    class Connection:
        def __init__(self, host, timeout):
            assert host == "generativelanguage.googleapis.com"
            assert timeout == 8

        def request(self, method, url, body, headers):
            sent.append((method, url, json.loads(body), headers))

        def getresponse(self):
            if not status:
                raise TimeoutError
            raw = json.dumps(
                {
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"text": json.dumps(response_body)}]},
                        }
                    ]
                }
            ).encode()
            return SimpleNamespace(status=status, read=lambda size: raw[:size])

        def close(self):
            pass

    monkeypatch.setattr(gemini, "HTTPSConnection", Connection)
    model = gemini.Gemini("fixture-key")
    if error:
        with pytest.raises(BackendError) as exc:
            model.classify("这两根梁用的是什么截面？", "fea2d", 2)
        assert exc.value.code == error
    else:
        assert model.classify("这两根梁用的是什么截面？", "fea2d", 2).args.targets == (2, 1)
    assert len(sent) == 1
    method, url, body, headers = sent[0]
    assert method == "POST" and url == "/v1beta/models/gemini-3.5-flash-lite:generateContent"
    assert headers["x-goog-api-key"] == "fixture-key"
    assert "fixture-key" not in json.dumps(body)
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert json.loads(body["contents"][0]["parts"][0]["text"]) == {
        "prompt": "这两根梁用的是什么截面？",
        "workspace": "fea2d",
        "selectedFrameCount": 2,
        "previousFrameCount": 0,
    }
