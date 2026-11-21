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
import numpy as np
import pytest
import uvicorn

from fea_backend.api.app import create_app
from fea_backend.domain.queries import ResultQuery
from fea_backend.sdk import FEAClient
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_r07_production import registry as registry
from tests.integration.db.test_web_workspace import TestOnlySPA
from tests.r07_cases import BACKEND, document, floor_expected, original

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]


@pytest.mark.parametrize("kind", ("floor", "body", "building"))
def test_r07_real_connected_building_ui_and_frozen_result(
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
        "FEA_SOLVER_ALLOWLIST": '["native-connected-3d"]',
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
    name = "R07 synthetic browser " + kind
    prefix = f"/api/v1/projects/{project}"
    assert http[0].patch(prefix, headers=http[1][0], json=dict(name=name)).status_code == 200
    receipt = tmp_path / "browser.json"
    screenshot = tmp_path / "browser.png"
    if kind == "floor":
        field, entity, component, expected = (
            "nodal_rotation",
            f"node:{document(kind)['model']['constraints'][0]['referenceNodeId']}",
            "RZ",
            float(floor_expected()[2]),
        )
    elif kind == "body":
        # Equilibrium on the 2m wall top: F3+F4=-1000N, F3-F4=-3000N.
        field, entity, component, expected = "constraint_force", "node:3", "FZ", -2000.0
    else:
        field, entity, component, expected = "story_force", "story2", "FX", 5000.0
    token = http[1][0]["Authorization"].removeprefix("Bearer ")
    env = {
        **os.environ,
        "FEA_BROWSER_ORIGIN": origin,
        "FEA_BROWSER_CONNECTED_KIND": kind,
        "FEA_BROWSER_FIELD": field,
        "FEA_BROWSER_ENTITY": entity,
        "FEA_BROWSER_COMPONENT": component,
        "FEA_BROWSER_EXPECTED": str(expected),
        "FEA_BROWSER_PROJECT": str(project),
        "FEA_BROWSER_PROJECT_NAME": name,
        "FEA_BROWSER_TENANT": str(pipeline[3][0].tenant_id),
        "FEA_BROWSER_TOKEN": token,
        "FEA_BROWSER_FIXTURE": str(BACKEND / f"examples/native-completion/R07/{kind}.json"),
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
            ["node", str(BACKEND / "scripts/browser_connected_acceptance.mjs")],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        assert result.returncode == 0, result.stdout + result.stderr + str(failures)
        evidence = json.loads(receipt.read_text(encoding="utf-8"))
        assert evidence["status"] == "passed" and not failures
        assert worker_evidence == dict(exit_code=0, status="processed", job_id=evidence["jobId"])
        evidence["worker_cli"] = worker_evidence
        assert evidence["displayValue"] == pytest.approx(expected, rel=2e-6)
        query = ResultQuery(
            field=field, entity_ids=(entity,), components=(component,), case_ids=("case:1",)
        )
        with FEAClient(origin, token) as sdk:
            summary = sdk.summary(project, job_id=UUID(evidence["jobId"]))
            rows = list(sdk.query_results(project, summary.result_id, query))
            actual = rows[0].components[0]
            assert actual == pytest.approx(expected, rel=2e-9, abs=1e-10)
            samples = []
            if kind == "body":
                couple = list(
                    sdk.query_results(
                        project,
                        summary.result_id,
                        ResultQuery(
                            field="constraint_force",
                            entity_ids=("node:3", "node:4"),
                            components=("FZ",),
                            case_ids=("case:1",),
                        ),
                    )
                )
                values = {r.entity_id: r.components[0] for r in couple}
                assert values["node:3"] + values["node:4"] == pytest.approx(-1000.0, abs=1e-7)
                assert values["node:3"] - values["node:4"] == pytest.approx(-3000.0, abs=1e-7)
                samples = list(
                    sdk.query_results(
                        project,
                        summary.result_id,
                        ResultQuery(
                            field="constraint_force",
                            case_ids=("case:1",),
                        ),
                    )
                )
                assert any(r.generated_for_member and r.rigid_reference_node_id for r in samples)
            if kind == "building":
                independent = []
                source = original(kind)
                points = {n["id"]: np.array(n["coordinates"]) for n in source["nodes"]}
                for level in (1, 2, 3):
                    wrench = np.zeros(6)
                    for load in source["loads"]:
                        if points[load["target_id"]][2] > (level - 1) * 3:
                            f = np.array(load["force"])
                            wrench[:3] += f
                            wrench[3:] += np.array(load["moment"]) + np.cross(
                                points[load["target_id"]] - [0, 0, (level - 1) * 3], f
                            )
                    values = []
                    for name in ("story_force", "story_moment"):
                        values.extend(
                            list(
                                sdk.query_results(
                                    project,
                                    summary.result_id,
                                    ResultQuery(
                                        field=name,
                                        entity_ids=(f"story{level}",),
                                        case_ids=("case:1",),
                                    ),
                                )
                            )[0].components
                        )
                    assert values == pytest.approx(wrench, rel=2e-9, abs=1e-7)
                    independent.append(
                        dict(
                            story=level,
                            expected=wrench.tolist(),
                            actual=values,
                            absolute_errors=np.abs(np.array(values) - wrench).tolist(),
                        )
                    )
                evidence["independent_cut_wrenches"] = independent
                for n in document(kind)["model"]["nodes"]:
                    if "UX" in n["restraints"]:
                        u = list(
                            sdk.query_results(
                                project,
                                summary.result_id,
                                ResultQuery(
                                    field="nodal_translation",
                                    entity_ids=(f"node:{n['id']}",),
                                    components=("UX",),
                                    case_ids=("case:1",),
                                ),
                            )
                        )[0].components[0]
                        assert u == pytest.approx(0.002, abs=1e-12)
                samples = list(
                    sdk.query_results(
                        project,
                        summary.result_id,
                        ResultQuery(
                            field="pier_force", entity_ids=("pierX_1",), case_ids=("case:1",)
                        ),
                    )
                )
                assert {r.building_location.interface for r in samples} == {"top", "bottom"}
                settlement = list(
                    sdk.query_results(
                        project,
                        summary.result_id,
                        ResultQuery(
                            field="nodal_translation",
                            entity_ids=("node:1",),
                            components=("UZ",),
                            case_ids=("case:1",),
                        ),
                    )
                )[0].components[0]
                assert settlement == pytest.approx(-1e-5, abs=1e-12)
                evidence["vertical_settlement"] = dict(
                    entity="node:1",
                    component="UZ",
                    expected=-1e-5,
                    actual=settlement,
                    absolute_error=abs(settlement + 1e-5),
                )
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
            if kind == "building":
                assert frozen["canonical_model"]["building"] == document(kind)["model"]["building"]
        evidence["float64_check"] = dict(
            field=field,
            entity=entity,
            component=component,
            expected=expected,
            api=response.json()["rows"][0]["components"][0],
            sdk=actual,
            absolute_error=abs(actual - expected),
            relative_tolerance=2e-9,
        )
        evidence["frozen_samples"] = [r.model_dump(mode="json") for r in samples]
        receipt.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    finally:
        out = completion_evidence("R08" if os.environ.get("FEA_BROWSER_R08") else "R07")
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
