"""Actual shared 2D/3D edit -> FE preview/approval -> frozen Worker -> exact probe."""

import json
import os
import shutil
import socket
import subprocess
import threading
import time
from uuid import UUID

import pytest
import uvicorn

from fea_backend.api.app import create_app
from fea_backend.domain.queries import ResultQuery
from fea_backend.sdk import FEAClient
from tests.contracts.test_r10_mesh import mesh_document
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_r09_browser import file_hashes
from tests.integration.db.test_r10_mesh import registry as registry
from tests.integration.db.test_r10_mesh import run_worker, worker_environment
from tests.integration.db.test_web_workspace import TestOnlySPA
from tests.r06_cases import BACKEND

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]


@pytest.mark.parametrize("kind", ["plane-stress", "shell-thick"])
def test_real_mesh_edit_preview_history_approval_worker_and_probe(
    http, pipeline, registry, tmp_path, app_url, queue_engine, kind
):
    client, headers, _, original = http
    project = pipeline[3][0].project_id
    prefix = f"/api/v1/projects/{project}"
    name = "R10 real mesh " + kind
    assert client.patch(prefix, headers=headers[0], json=dict(name=name)).status_code == 200
    dist = BACKEND.parent / "frontend/dist"
    before_sources = file_hashes(BACKEND.parent / "frontend/src")
    before_build = file_hashes(dist)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(32)
    origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
    app = create_app(original.state.settings.model_copy(update=dict(allowed_origins=(origin,))))
    app.mount("/", TestOnlySPA(directory=dist, html=True))
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=0,
            log_config=None,
            access_log=False,
            timeout_graceful_shutdown=1,
        )
    )
    serving = threading.Thread(target=server.run, kwargs=dict(sockets=[listener]), daemon=True)
    stop = threading.Event()
    requested = tmp_path / "job-id"
    sdk_path = tmp_path / "sdk.json"
    token = headers[0]["Authorization"].removeprefix("Bearer ")
    failures = []
    workers = []

    def work_when_requested():
        try:
            while not stop.wait(0.02):
                if not requested.exists():
                    continue
                job_id = UUID(requested.read_text(encoding="utf-8"))
                queued = client.get(prefix + f"/analysis-jobs/{job_id}", headers=headers[0]).json()
                selected = client.get(
                    prefix + f"/analysis-plans/{queued['plan_id']}", headers=headers[0]
                ).json()["plan"]["solver"]["engine"]
                outcome = run_worker(
                    worker_environment(original, registry, app_url, queue_engine, engine=selected)
                )
                assert outcome["job_id"] == str(job_id)
                workers.append(outcome)
                with FEAClient(origin, token) as sdk:
                    overview = sdk.summary(project, job_id=job_id)
                    assert overview.quality == "passed"
                    field = "plane_stress" if kind == "plane-stress" else "shell_surface_stress"
                    entity = "area:1" if kind == "plane-stress" else "shell:1"
                    plan = client.get(
                        prefix + f"/analysis-plans/{overview.plan_id}", headers=headers[0]
                    ).json()["plan"]
                    mesh_hash = plan["execution"]["mesh"]["mesh_hash"]
                    rows = list(
                        sdk.query_results(
                            project,
                            overview.result_id,
                            ResultQuery(
                                field=field, entity_ids=(entity,), mesh_hash=mesh_hash, limit=200
                            ),
                        )
                    )
                    assert rows and all(r.entity_id == entity and r.mesh_cell_id for r in rows)
                    value = dict(
                        mesh_hash=mesh_hash, rows=[r.model_dump(mode="json") for r in rows]
                    )
                    # Atomic local handoff: the browser never reads partially written JSON.
                    ready = sdk_path.with_suffix(".ready")
                    ready.write_text(json.dumps(value), encoding="utf-8")
                    ready.replace(sdk_path)
                return
        except Exception as exc:
            failures.append(f"{type(exc).__name__}: {exc}")

    working = threading.Thread(target=work_when_requested, daemon=True)
    receipt = tmp_path / "browser.json"
    screenshot = tmp_path / "browser.png"
    fixture = tmp_path / "fixture.json"
    dimension = 2 if kind == "plane-stress" else 3
    fixture.write_text(
        json.dumps(dict(kind=kind, dimension=dimension, document=mesh_document(kind))),
        encoding="utf-8",
    )
    try:
        serving.start()
        working.start()
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        browser = subprocess.run(
            ["node", str(BACKEND / "scripts/browser_mesh_acceptance.mjs")],
            env={
                **os.environ,
                "FEA_BROWSER_ORIGIN": origin,
                "FEA_BROWSER_PROJECT": str(project),
                "FEA_BROWSER_PROJECT_NAME": name,
                "FEA_BROWSER_TENANT": str(pipeline[3][0].tenant_id),
                "FEA_BROWSER_TOKEN": token,
                "FEA_BROWSER_FIXTURE": str(fixture),
                "FEA_BROWSER_JOB": str(requested),
                "FEA_BROWSER_SDK": str(sdk_path),
                "FEA_BROWSER_RECEIPT": str(receipt),
                "FEA_BROWSER_SCREENSHOT": str(screenshot),
            },
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        assert browser.returncode == 0, browser.stdout + browser.stderr + str(failures)
        evidence = json.loads(receipt.read_text(encoding="utf-8"))
        assert evidence["status"] == "passed" and not failures and len(workers) == 1
        assert before_sources == file_hashes(
            BACKEND.parent / "frontend/src"
        ) and before_build == file_hashes(dist)
        evidence.update(
            frontend_source_sha256=before_sources,
            frontend_build_sha256=before_build,
            worker_cli=workers,
        )
        receipt.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    finally:
        out = completion_evidence("R10")
        out.mkdir(parents=True, exist_ok=True)
        round_name = os.environ.get("FEA_R10_BROWSER_ROUND", "1")
        for source, suffix in ((receipt, "json"), (screenshot, "png")):
            if source.exists():
                shutil.copy2(source, out / f"browser-{kind}-round{round_name}.{suffix}")
        stop.set()
        working.join(timeout=50)
        server.should_exit = True
        serving.join(timeout=5)
        listener.close()
        assert not working.is_alive() and not serving.is_alive()
