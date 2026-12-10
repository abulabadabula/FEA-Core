"""Loopback FastAPI for the Structural Agent browser regression."""

import json
import socket
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from uuid import UUID

import uvicorn
from fea_backend.api.app import create_app
from fea_backend.api.dependencies.security import current_identity
from fea_backend.config import Settings
from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.security import AuthenticatedIdentity


def authenticate():
    return AuthenticatedIdentity(
        principal_id=UUID(int=100),
        kind="local",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


def authorize(identity, project, action):
    assert action == "model:read"
    return None, ProjectScope(
        tenant_id=UUID(int=200), project_id=project, principal_id=identity.principal_id
    )


class RecordedProvider:
    def generate(self, messages, tools, schema, *, timeout, max_output_tokens):
        context = messages[1]
        if context["prompt"] == "Calculate an 80 by 120 mm rectangular section":
            if messages[-1]["role"] == "tool":
                return json.dumps({"kind": "answer", "answer": "Review the section dimensions."})
            return json.dumps(
                {
                    "kind": "call_tool",
                    "name": "run_calc",
                    "args": {
                        "tool_id": "section-properties",
                        "inputs": {"shape": "rectangle", "widthMm": 80, "depthMm": 120},
                    },
                }
            )
        properties = context["prompt"] == "what are their properties?"
        if messages[-1]["role"] == "tool":
            refs = messages[-1]["references"]
            assert "[[A.frames.0.sectionName]]" in refs
            return json.dumps(
                {
                    "kind": "answer",
                    "answer": "First frame area: [[A.frames.0.properties.A]] m²."
                    if properties
                    else "第一根梁的截面为 [[A.frames.0.sectionName]]。",
                    "evidence": ["A"],
                }
            )
        if properties:
            assert context["previousFrameCount"] == 2 and context["selectedFrameCount"] == 1
            return json.dumps(
                {
                    "kind": "call_tool",
                    "name": "query_frame_section_properties",
                    "args": {"scope": "previous"},
                }
            )
        assert context["prompt"] == "这两根梁用的是什么截面？"
        assert context["workspace"] in ("fea2d", "fea3d") and context["selectedFrameCount"] == 2
        return json.dumps({"kind": "call_tool", "name": "query_frame_sections", "args": {}})


with TemporaryDirectory(prefix="fea_agent_browser_") as data, socket.socket() as listener:
    settings = Settings(profile="local", database_url=None, data_dir=Path(data))
    authorization = SimpleNamespace(require=authorize)
    models = SimpleNamespace(authorization=authorization, work=None)
    app = create_app(settings, authorization=authorization, model_service=models)
    app.dependency_overrides[current_identity] = authenticate
    app.state.agent.provider = RecordedProvider()
    listener.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))

    def stop():
        sys.stdin.read()
        server.should_exit = True

    Thread(target=stop, daemon=True).start()
    print(f"AGENT_FIXTURE_PORT={listener.getsockname()[1]}", flush=True)
    server.run(sockets=[listener])
