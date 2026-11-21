"""Actual modal UI with installed Worker and real PostgreSQL."""

import json
import math
import os
import shutil
import socket
import subprocess
import threading
import time

import pytest
import uvicorn

from fea_backend.api.app import create_app
from fea_backend.sdk import FEAClient
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import registry as registry
from tests.integration.db.test_web_workspace import TestOnlySPA
from tests.r05_cases import BACKEND, document
from tests.r06_cases import document as surface_document
from tests.r07_cases import document as connected_document

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]


@pytest.mark.parametrize("kind", ["tip"])
def test_r12_mass_policy_trace_and_reference_browser(
    http, pipeline, tmp_path, app_url, queue_engine, kind
):
    dist = BACKEND.parent / "frontend/dist"
    assert (dist / "index.html").is_file()
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(32)
    port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    app = create_app(http[3].state.settings.model_copy(update={"allowed_origins": (origin,)}))
    app.mount("/", TestOnlySPA(directory=dist, html=True))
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
    server_thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    stop = threading.Event()
    start = tmp_path / "start-worker"
    failures = []
    worker_evidence = {}
    worker_env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("FEA_")},
        "FEA_PROFILE": "local",
        "FEA_DATABASE_URL": app_url,
        "FEA_WORKER_DATABASE_URL": queue_engine.url.render_as_string(hide_password=False),
        "FEA_SOLVER_ALLOWLIST": '["native-modal-3d"]',
        "FEA_DATA_DIR": str(http[3].state.settings.data_dir),
        "FEA_ARTIFACT_BACKEND": "local",
        "FEA_QUEUE_POLICY": http[3].state.settings.queue_policy.model_dump_json(),
        "FEA_WORKER_PROCESSES": "1",
        "FEA_BLAS_THREADS": "1",
    }

    def work():
        try:
            while not stop.wait(0.05):
                if start.exists():
                    result = subprocess.run(
                        [
                            os.environ["FEA_TEST_RUNTIME_PYTHON"],
                            "-I",
                            "-m",
                            "fea_backend.workers",
                            "--once",
                        ],
                        env=worker_env,
                        cwd=tmp_path,
                        capture_output=True,
                        text=True,
                        # The UI freezes a 120s job; allow 60s for installed startup.
                        # The numerical child still enforces the frozen 120s limit.
                        timeout=180,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                    )
                    worker_evidence["exit_code"] = result.returncode
                    (tmp_path / "worker.json").write_text(
                        json.dumps(dict(exit_code=result.returncode, stdout=result.stdout)),
                        encoding="utf-8",
                    )
                    if result.returncode:
                        failures.append("WORKER_CLI_FAILED")
                    else:
                        worker_evidence.update(json.loads(result.stdout))
                    return
        except BaseException as exc:
            failures.append(getattr(exc, "code", type(exc).__name__))

    worker = threading.Thread(target=work, daemon=True)
    project = pipeline[3][0].project_id
    name = "R12 synthetic modal browser " + kind
    prefix = f"/api/v1/projects/{project}"
    assert http[0].patch(prefix, headers=http[1][0], json=dict(name=name)).status_code == 200
    receipt = tmp_path / "browser.json"
    screenshot = tmp_path / "browser.png"
    token = http[1][0]["Authorization"].removeprefix("Bearer ")
    env = {
        **os.environ,
        "FEA_BROWSER_ORIGIN": origin,
        "FEA_BROWSER_MODAL_KIND": kind,
        "FEA_BROWSER_PROJECT": str(project),
        "FEA_BROWSER_PROJECT_NAME": name,
        "FEA_BROWSER_TENANT": str(pipeline[3][0].tenant_id),
        "FEA_BROWSER_TOKEN": token,
        "FEA_BROWSER_FIXTURE": str(tmp_path / "source.json"),
        "FEA_BROWSER_START_WORKER": str(start),
        "FEA_BROWSER_RECEIPT": str(receipt),
        "FEA_BROWSER_SCREENSHOT": str(screenshot),
    }
    (tmp_path / "source.json").write_text(
        json.dumps(
            document(3)
            if kind == "tip"
            else surface_document("shell-thick")
            if kind == "shell"
            else connected_document("floor" if kind == "floor" else "body")
        ),
        encoding="utf-8",
    )
    server_thread.start()
    worker.start()
    try:
        until = time.monotonic() + 10
        while not server.started and server_thread.is_alive() and time.monotonic() < until:
            time.sleep(0.01)
        assert server.started
        result = subprocess.run(
            [
                "node",
                str(
                    BACKEND
                    / "scripts"
                    / (
                        "browser_modal_mass_acceptance.mjs"
                        if kind == "wall"
                        else "browser_modal_mass_acceptance.mjs"
                    )
                ),
            ],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        assert result.returncode == 0, result.stdout + result.stderr + str(failures)
        evidence = json.loads(receipt.read_text(encoding="utf-8"))
        assert evidence["status"] == "passed" and not failures
        assert worker_evidence == dict(exit_code=0, status="processed", job_id=evidence["jobId"])
        evidence["worker_cli"] = worker_evidence
        if kind == "tip":
            expected = [
                math.sqrt(k / (1000 + 1000 / 9.81 + 7850 * 0.01 * 3 / 2)) / (2 * math.pi)
                for k in (3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27, 200e9 * 0.01 / 3)
            ]
            assert evidence["frequencies"] == pytest.approx(expected, rel=1e-10)
            evidence["analytical_frequencies"] = expected
        assert evidence["mass_trace_sdk"] and evidence["reference_verified"]
        assert evidence["duplicate_mass_rejected"] and evidence["negative_projection_rejected"]
        assert evidence["sdk_exact_probe"]
        if kind == "wall":
            assert evidence["compiled_mapping"] and evidence["playback"]
        else:
            assert evidence["playback"] and evidence["cancelled_read"]
        receipt.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    finally:
        out = completion_evidence("R12")
        for source, extension in ((receipt, "json"), (screenshot, "png")):
            if source.is_file():
                shutil.copy2(source, out / f"browser-modal-{kind}.{extension}")
        stop.set()
        if server.started:
            with FEAClient(origin, token) as sdk:
                for job in sdk.jobs(project):
                    if job.state not in {"succeeded", "failed", "cancelled"}:
                        sdk.cancel(project, job.job_id)
        worker.join(timeout=130)
        server.should_exit = True
        server_thread.join(timeout=5)
        listener.close()
        assert not worker.is_alive() and not server_thread.is_alive(), (
            "Temporary services must stop"
        )
