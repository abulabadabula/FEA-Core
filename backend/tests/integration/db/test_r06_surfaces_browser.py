"""Actual built surface UI, real PG/Windows child, float64 HTTP/SDK and frozen samples."""

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from uuid import UUID

import httpx
import pytest
import uvicorn

from fea_backend.api.app import create_app
from fea_backend.domain.queries import ResultQuery
from fea_backend.sdk import FEAClient
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_r06_surface_production import registry as registry
from tests.integration.db.test_web_workspace import TestOnlySPA
from tests.r06_cases import BACKEND, KINDS, browser_tip, dimension

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]


@pytest.mark.parametrize("kind", KINDS)
def test_r06_real_surface_ui_loads_sampling_refresh_and_frozen_result(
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
        **os.environ,
        "FEA_DATABASE_URL": app_url,
        "FEA_WORKER_DATABASE_URL": queue_engine.url.render_as_string(hide_password=False),
        "FEA_SOLVER_ALLOWLIST": '["native-plane-2d","native-shell-3d"]',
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
                        [sys.executable, "-I", "-m", "fea_backend.workers", "--once"],
                        env=worker_env,
                        capture_output=True,
                        text=True,
                        timeout=45,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                    )
                    worker_evidence["exit_code"] = result.returncode
                    if result.returncode:
                        failures.append("WORKER_CLI_FAILED")
                    else:
                        worker_evidence.update(json.loads(result.stdout))
                    return
        except BaseException as exc:
            failures.append(getattr(exc, "code", type(exc).__name__))

    worker = threading.Thread(target=work, daemon=True)
    project = pipeline[3][0].project_id
    name = "R06 synthetic browser " + kind
    prefix = f"/api/v1/projects/{project}"
    assert http[0].patch(prefix, headers=http[1][0], json=dict(name=name)).status_code == 200
    receipt = tmp_path / "browser.json"
    screenshot = tmp_path / "browser.png"
    component, expected = browser_tip(kind)
    token = http[1][0]["Authorization"].removeprefix("Bearer ")
    env = {
        **os.environ,
        "FEA_BROWSER_ORIGIN": origin,
        "FEA_BROWSER_SURFACE_KIND": kind,
        "FEA_BROWSER_DIMENSION": str(dimension(kind)),
        "FEA_BROWSER_COMPONENT": component,
        "FEA_BROWSER_EXPECTED": str(expected),
        "FEA_BROWSER_PROJECT": str(project),
        "FEA_BROWSER_PROJECT_NAME": name,
        "FEA_BROWSER_TENANT": str(pipeline[3][0].tenant_id),
        "FEA_BROWSER_TOKEN": token,
        "FEA_BROWSER_FIXTURE": str(
            BACKEND / f"examples/native-completion/R06/browser-source-{kind}.json"
        ),
        "FEA_BROWSER_START_WORKER": str(start),
        "FEA_BROWSER_RECEIPT": str(receipt),
        "FEA_BROWSER_SCREENSHOT": str(screenshot),
    }
    server_thread.start()
    worker.start()
    try:
        until = time.monotonic() + 10
        while not server.started and server_thread.is_alive() and time.monotonic() < until:
            time.sleep(0.01)
        assert server.started
        result = subprocess.run(
            ["node", str(BACKEND / "scripts/browser_surfaces_acceptance.mjs")],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        assert result.returncode == 0, result.stdout + result.stderr + str(failures)
        evidence = json.loads(receipt.read_text())
        assert evidence["status"] == "passed" and not failures
        assert worker_evidence == dict(exit_code=0, status="processed", job_id=evidence["jobId"])
        evidence["worker_cli"] = worker_evidence
        assert evidence["displayValue"] == pytest.approx(expected, rel=2e-6)
        query = ResultQuery(
            field="nodal_translation",
            entity_ids=("node:2",),
            components=(component,),
            case_ids=("case:1",),
        )
        with FEAClient(origin, token) as sdk:
            summary = sdk.summary(project, job_id=UUID(evidence["jobId"]))
            rows = list(sdk.query_results(project, summary.result_id, query))
            actual = rows[0].components[0]
            assert actual == pytest.approx(expected, rel=2e-11)
            field = "plane_stress" if dimension(kind) == 2 else "shell_surface_stress"
            samples = list(
                sdk.query_results(
                    project,
                    summary.result_id,
                    ResultQuery(
                        field=field,
                        entity_ids=("area:1" if dimension(kind) == 2 else "shell:1",),
                        components=("SXX",),
                        limit=2,
                    ),
                )
            )
            assert len(samples) == (
                4 if dimension(kind) == 2 else 8 if kind in ("membrane", "shell-thick") else 18
            )
            assert all(
                s.point_index is not None and s.natural_coordinates is not None for s in samples
            )
            if dimension(kind) == 3:
                assert {s.surface_side for s in samples} == {"top", "bottom"}
        with httpx.Client(base_url=origin, trust_env=False, timeout=15) as api:
            response = api.post(
                prefix + f"/results/{summary.result_id}/queries",
                headers=http[1][0],
                json=query.model_dump(mode="json"),
            )
            assert response.status_code == 200, response.text
            assert response.json()["rows"][0]["components"] == list(rows[0].components)
            frozen = api.get(
                prefix + f"/revisions/{evidence['revisionId']}", headers=http[1][0]
            ).json()
            assert summary.revision_id == UUID(frozen["metadata"]["revision_id"])
            assert summary.plan_id == UUID(evidence["planId"])
        evidence["float64_check"] = dict(
            field="nodal_translation",
            entity="node:2",
            component=component,
            unit="m",
            expected=expected,
            api=response.json()["rows"][0]["components"][0],
            sdk=actual,
            absolute_error=abs(actual - expected),
            relative_tolerance=2e-11,
        )
        evidence["frozen_samples"] = [s.model_dump(mode="json") for s in samples]
        receipt.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    finally:
        out = completion_evidence("R06")
        for source, extension in ((receipt, "json"), (screenshot, "png")):
            if source.is_file():
                shutil.copy2(source, out / f"browser-{kind}.{extension}")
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
