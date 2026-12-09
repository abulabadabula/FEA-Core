"""Loopback FastAPI for the Structural Agent browser regression."""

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
from fea_backend.application.agent.contracts import AgentTool, AgentToolArgs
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


def classify(prompt, workspace, count, previous_count):
    if prompt == "what are their properties?":
        assert previous_count == 2 and count == 1
        return AgentTool(
            kind="call_tool",
            name="query_frame_section_properties",
            args=AgentToolArgs(scope="previous"),
        )
    assert prompt == "这两根梁用的是什么截面？"
    assert workspace in ("fea2d", "fea3d") and count == 2
    return AgentTool(kind="call_tool", name="query_frame_sections", args=AgentToolArgs())


with TemporaryDirectory(prefix="fea_agent_browser_") as data, socket.socket() as listener:
    settings = Settings(profile="local", database_url=None, data_dir=Path(data))
    authorization = SimpleNamespace(require=authorize)
    models = SimpleNamespace(authorization=authorization, work=None)
    app = create_app(settings, authorization=authorization, model_service=models)
    app.dependency_overrides[current_identity] = authenticate
    app.state.agent.classify = classify
    listener.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))

    def stop():
        sys.stdin.read()
        server.should_exit = True

    Thread(target=stop, daemon=True).start()
    print(f"AGENT_FIXTURE_PORT={listener.getsockname()[1]}", flush=True)
    server.run(sockets=[listener])
