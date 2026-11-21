"""Real loopback TCP, Uvicorn/h11 and httpx; real PostgreSQL and current authorization."""

import socket
import threading
import time
from datetime import UTC, datetime

import httpx
import pytest
import uvicorn
from sqlalchemy import update

from fea_backend.api.app import create_app
from fea_backend.domain.execution import PublishedResult
from fea_backend.infrastructure.db.mappings import CredentialRow
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import plan_and_submit, save
from tests.integration.db.test_http_jobs import registry as registry

pytestmark = pytest.mark.postgres


@pytest.fixture
def network(http):
    app = create_app(http[3].state.settings)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(32)
    port = listener.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            http="h11",
            ws="none",
            log_config=None,
            access_log=False,
            timeout_graceful_shutdown=1,
        )
    )
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        until = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < until:
            time.sleep(0.01)
        assert server.started, "Loopback HTTP server did not start"
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5) as client:
            yield client, app
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        listener.close()
        assert not thread.is_alive(), "Temporary HTTP server did not stop"


def wait_released(app):
    until = time.monotonic() + 3
    while app.state.stream_gate.active and time.monotonic() < until:
        time.sleep(0.01)
    assert app.state.stream_gate.active == 0


def test_actual_socket_sse_disconnect_and_resume(network, http, pipeline, cantilever):
    client, app = network
    # This test must prove disconnect cleanup, not the 0.3s fixture deadline.
    # Its deadline exceeds wait_released's 3s assertion window; deadline behavior
    # remains covered separately with the original short limits.
    app.state.settings = app.state.settings.model_copy(update={"sse_max_seconds": 5.0})
    context = (client, *http[1:])
    prefix, revision = save(context, pipeline, cantilever)
    submitted, _ = plan_and_submit(context, prefix, revision)
    path = submitted.headers["Location"] + "/events"
    with client.stream("GET", path, headers=http[1][0]) as response:
        assert response.status_code == 200
        lines = response.iter_lines()  # Keep the actual TCP reader alive until explicit close.
        assert next(lines) == "id: 1"
        assert app.state.stream_gate.active == 1
    wait_released(app)  # actual TCP client disconnect, not a mocked service flag
    replay = client.get(path + "?follow=false", headers={**http[1][0], "Last-Event-ID": "1"})
    assert replay.status_code == 200 and "id: 1\n" not in replay.text
    wait_released(app)


@pytest.mark.windows_process
def test_actual_socket_complete_worker_flow(network, http, pipeline, cantilever):
    client, app = network
    context = (client, *http[1:])
    prefix, revision = save(context, pipeline, cantilever)
    submitted, _ = plan_and_submit(context, prefix, revision)
    result = http[2].tick()
    assert isinstance(result, PublishedResult)
    path = submitted.headers["Location"]
    assert client.get(path, headers=http[1][0]).json()["state"] == "succeeded"
    assert "SUCCEEDED" in client.get(path + "/events", headers=http[1][0]).text
    summary = client.get(path + "/result", headers=http[1][0])
    assert summary.status_code == 200 and summary.json()["quality"] == "passed"
    query = client.post(
        prefix + f"/results/{result.result_id}/queries",
        headers=http[1][0],
        json={"field": "nodal_translation", "components": ["UY"]},
    )
    assert query.status_code == 200 and len(query.json()["rows"]) == 2
    download = client.get(
        prefix + f"/artifacts/{result.fields_artifact.artifact_id}/download",
        headers={**http[1][0], "Range": "bytes=-32"},
    )
    assert download.status_code == 206 and len(download.content) == 32
    wait_released(app)


@pytest.mark.windows_process
def test_actual_socket_revocation_interrupts_download(
    network, http, pipeline, cantilever, admin_engine, monkeypatch
):
    import fea_backend.infrastructure.artifacts.local as local

    client, app = network
    context = (client, *http[1:])
    prefix, revision = save(context, pipeline, cantilever)
    plan_and_submit(context, prefix, revision)
    result = http[2].tick()
    assert isinstance(result, PublishedResult)
    monkeypatch.setattr(
        local, "CHUNK", 64
    )  # real reads, smaller chunks for deterministic revocation
    original, calls = app.state.artifacts.reauthorize, []

    def revoke(identity, project_id, artifact_id):
        calls.append(artifact_id)
        if len(calls) == 2:
            with admin_engine.begin() as conn:
                conn.execute(
                    update(CredentialRow)
                    .where(CredentialRow.id == identity.credential_id)
                    .values(revoked_at=datetime.now(UTC))
                )
        return original(identity, project_id, artifact_id)

    monkeypatch.setattr(app.state.artifacts, "reauthorize", revoke)
    path = prefix + f"/artifacts/{result.fields_artifact.artifact_id}/download"
    received = bytearray()
    with pytest.raises(httpx.RemoteProtocolError):
        with client.stream("GET", path, headers=http[1][0]) as response:
            assert response.status_code == 200
            for chunk in response.iter_bytes():
                received.extend(chunk)
    assert len(calls) == 2 and len(received) < result.fields_artifact.byte_length
    wait_released(app)
    assert client.get(path, headers=http[1][0]).status_code == 401
