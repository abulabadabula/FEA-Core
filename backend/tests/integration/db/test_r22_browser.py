"""Built existing UI observes real installed Worker/scheduler lifecycle over PG."""

import json
import os
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from fea_backend.api.app import create_app
from fea_backend.infrastructure.identity.admin import write_private_file
from tests.evidence import completion_evidence
from tests.integration.db.test_deployment import RUNTIME_PYTHON
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_r09_browser import file_hashes
from tests.integration.db.test_web_workspace import TestOnlySPA
from tests.r06_cases import BACKEND

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]


def test_existing_connection_and_workflow_observe_installed_runtime(
    http, pipeline, app_url, queue_engine, tmp_path
):
    client, headers, _, original = http
    scope = pipeline[3][0]
    name = "R22 runtime observation"
    assert (
        client.patch(
            f"/api/v1/projects/{scope.project_id}", headers=headers[0], json={"name": name}
        ).status_code
        == 200
    )
    config = tmp_path / "runtime.env"
    values = dict(
        FEA_DATABASE_URL=app_url,
        FEA_WORKER_DATABASE_URL=queue_engine.url.render_as_string(hide_password=False),
        FEA_DATA_DIR=str(original.state.settings.data_dir),
        FEA_ARTIFACT_BACKEND="local",
        FEA_SOLVER_ALLOWLIST=json.dumps(original.state.settings.solver_allowlist),
        FEA_QUEUE_POLICY=original.state.settings.queue_policy.model_dump_json(),
        FEA_BLAS_THREADS="1",
        FEA_WORKER_PROCESSES="1",
    )
    write_private_file(config, "\n".join(k + "=" + json.dumps(v) for k, v in values.items()) + "\n")
    dist = BACKEND.parent / "frontend/dist"
    source_hashes, build_hashes = file_hashes(BACKEND.parent / "frontend/src"), file_hashes(dist)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(32)
    origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
    app = create_app(original.state.settings.model_copy(update={"allowed_origins": (origin,)}))
    app.mount("/", TestOnlySPA(directory=dist, html=True))
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=0,
            http="h11",
            ws="none",
            log_config=None,
            access_log=False,
            timeout_graceful_shutdown=1,
        )
    )
    serving = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    requested, ack = tmp_path / "control", tmp_path / "ack"
    stop, failures, processes = threading.Event(), [], []

    def start(component):
        marker = tmp_path / (component + ".stop")
        stream = (tmp_path / (component + ".log")).open("wb")
        process = subprocess.Popen(
            [
                RUNTIME_PYTHON,
                "-I",
                "-m",
                "fea_backend.cli",
                component,
                "--env-file",
                str(config),
                "--stop-file",
                str(marker),
            ],
            stdout=stream,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        processes.append((process, marker, stream))
        return process, marker

    def services():
        try:
            previous = ""
            while not stop.wait(0.02):
                command = requested.read_text() if requested.exists() else ""
                if command == previous or not command:
                    continue
                if command == "start":
                    start("scheduler")
                    worker, marker = start("worker")
                    deadline = time.monotonic() + 45
                    while not stop.is_set() and time.monotonic() < deadline:
                        if client.get("/api/v1/health/ready").status_code == 200:
                            break
                        assert worker.poll() is None
                        time.sleep(0.1)
                    else:
                        raise AssertionError("Installed services did not become ready")
                else:
                    assert command == "stop-worker"
                    marker.touch()
                    assert worker.wait(timeout=15) == 0
                ack.write_text(command)
                previous = command
        except Exception as exc:
            failures.append(str(exc))

    working = threading.Thread(target=services, daemon=True)
    receipt, screenshot = tmp_path / "browser.json", tmp_path / "browser.png"
    try:
        serving.start()
        working.start()
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        result = subprocess.run(
            ["node", str(BACKEND / "scripts/browser_runtime_acceptance.mjs")],
            env={
                **os.environ,
                "FEA_BROWSER_ORIGIN": origin,
                "FEA_BROWSER_PROJECT": str(scope.project_id),
                "FEA_BROWSER_PROJECT_NAME": name,
                "FEA_BROWSER_TENANT": str(scope.tenant_id),
                "FEA_BROWSER_TOKEN": headers[0]["Authorization"][7:],
                "FEA_BROWSER_CONTROL": str(requested),
                "FEA_BROWSER_ACK": str(ack),
                "FEA_BROWSER_RECEIPT": str(receipt),
                "FEA_BROWSER_SCREENSHOT": str(screenshot),
            },
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert result.returncode == 0, result.stderr + str(failures)
        assert not failures
        assert source_hashes == file_hashes(BACKEND.parent / "frontend/src")
        assert build_hashes == file_hashes(dist)
        value = json.loads(receipt.read_text())
        value.update(
            runtime_python=str(Path(RUNTIME_PYTHON).resolve()),
            frontend_source_sha256=source_hashes,
            frontend_build_sha256=build_hashes,
        )
        receipt.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    finally:
        stop.set()
        working.join(timeout=50)
        for process, marker, _ in processes:
            if process.poll() is None:
                marker.touch(exist_ok=True)
        for process, _, stream in processes:
            try:
                process.wait(timeout=20)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
                stream.close()
        server.should_exit = True
        serving.join(timeout=5)
        listener.close()
        out = completion_evidence("R22")
        number = os.environ.get("FEA_R22_BROWSER_ROUND", "1")
        for path in (receipt, screenshot):
            if path.exists():
                shutil.copy2(path, out / ("browser-round" + number + path.suffix))
        assert not working.is_alive() and not serving.is_alive()
