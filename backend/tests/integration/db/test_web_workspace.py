"""Opt-in real built frontend → TCP API → RLS → Windows child acceptance."""

import json
import math
import os
import socket
import subprocess
import threading
import time
from pathlib import Path
from uuid import UUID

import httpx
import pytest
import uvicorn
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles

from fea_backend.api.app import create_app
from fea_backend.domain.queries import ResultQuery
from fea_backend.sdk import FEAClient
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import registry as registry

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]
BACKEND = Path(__file__).resolve().parents[3]


class TestOnlySPA(StaticFiles):
    __test__ = False

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code == 404 and not path.startswith("api/"):
                return await super().get_response("index.html", scope)
            raise


@pytest.mark.parametrize("dimension", [2, 3])
def test_actual_workspace_refresh_edit_sdk_api_equivalence(
    http, pipeline, tmp_path, dimension, section_case=False, contract_case=False, frame_case=False
):
    dist = BACKEND.parent / "frontend/dist"
    assert (dist / "index.html").is_file(), "Build frontend with VITE_FEA_PROFILE=local first"
    module = Path(os.environ["FEA_BROWSER_MODULE"])
    executable = Path(os.environ["FEA_BROWSER_EXECUTABLE"])
    assert module.exists() and executable.is_file(), "Supply actual Playwright and browser paths"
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
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    stop = threading.Event()
    start = tmp_path / "start-worker"
    failures = []

    def work():
        try:
            while not stop.wait(0.05):
                if start.exists():
                    if section_case or frame_case:
                        start.unlink()  # Each job has its own explicit UI submission signal.
                    http[2].tick()
                    if not (section_case or frame_case):
                        return  # The R03 path explicitly runs an EB job and a Timoshenko job.
        except BaseException as exc:
            failures.append(getattr(exc, "code", type(exc).__name__))

    worker = threading.Thread(target=work, daemon=True)
    thread.start()
    worker.start()
    project = pipeline[3][0].project_id
    project_name = f"Browser acceptance {dimension}D"
    assert (
        http[0]
        .patch(f"/api/v1/projects/{project}", headers=http[1][0], json={"name": project_name})
        .status_code
        == 200
    )
    receipt = tmp_path / "browser.json"
    try:
        until = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < until:
            time.sleep(0.01)
        assert server.started
        env = {
            **os.environ,
            "FEA_BROWSER_ORIGIN": origin,
            "FEA_BROWSER_DIMENSION": str(dimension),
            "FEA_BROWSER_PROJECT": str(project),
            "FEA_BROWSER_PROJECT_NAME": project_name,
            "FEA_BROWSER_TENANT": str(pipeline[3][0].tenant_id),
            "FEA_BROWSER_TOKEN": http[1][0]["Authorization"].removeprefix("Bearer "),
            "FEA_BROWSER_FIXTURE": str(
                BACKEND / f"examples/native-completion/R05/frame{dimension}d-base.json"
            )
            if frame_case
            else str(BACKEND / "examples/native-completion/R04/area-project.json")
            if contract_case
            else str(BACKEND / "examples/native-completion/R03/section-project.json")
            if section_case
            else str(BACKEND / f"examples/clients/cantilever-fea{dimension}d.json"),
            "FEA_BROWSER_START_WORKER": str(start),
            "FEA_BROWSER_RECEIPT": str(receipt),
            "FEA_BROWSER_SCREENSHOT": str(tmp_path / "browser.png"),
        }
        result = subprocess.run(
            [
                "node",
                str(
                    BACKEND
                    / "scripts"
                    / (
                        "browser_frames_acceptance.mjs"
                        if frame_case
                        else "browser_sections_acceptance.mjs"
                        if section_case
                        else "browser_contracts_acceptance.mjs"
                        if contract_case
                        else "browser_acceptance.mjs"
                    )
                ),
            ],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        assert result.returncode == 0, result.stdout + result.stderr + str(failures)
        evidence = json.loads(receipt.read_text())
        if section_case:
            assert evidence["status"] == "passed"
        inertia = 8.33e-6 if dimension == 2 else math.pi * 0.1**4 / 64
        expected = -1000 * 3**3 / (3 * 200e9 * inertia)
        if section_case:
            expected = -1000 * 0.6**3 / (3 * 200e9 * 0.0002) - 1000 * 0.6 / ((200e9 / 2.6) * 0.01)
        if contract_case:
            expected = 120 / (0.1 * 1 * 200e9)  # F L / (t b E), independent uniaxial patch.
        if frame_case:
            from tests.r05_cases import tip

            expected = tip(
                dimension, "combination:1", roll=90 if dimension == 3 else 0, baseline=0.002
            )[1]
        with FEAClient(origin, env["FEA_BROWSER_TOKEN"]) as sdk:
            summary = sdk.summary(project, job_id=UUID(evidence["jobId"]))
            query = ResultQuery(
                field="nodal_translation",
                entity_ids=("node:2",),
                components=("UY",),
                case_ids=("combination:1",) if frame_case else (),
            )
            rows = list(sdk.query_results(project, summary.result_id, query))
            assert rows[0].components[0] == pytest.approx(expected, rel=2e-11)
        with httpx.Client(base_url=origin, trust_env=False, timeout=15) as api:
            direct = api.post(
                f"/api/v1/projects/{project}/results/{summary.result_id}/queries",
                headers=http[1][0],
                json=query.model_dump(mode="json"),
            )
            assert direct.status_code == 200
            assert direct.json()["rows"][0]["components"] == list(rows[0].components)
            if contract_case or frame_case:
                actual = rows[0].components[0]
                assert actual is not None
                evidence["float64_check"] = dict(
                    field="nodal_translation",
                    entity="node:2",
                    component="UY",
                    unit="m",
                    expected=expected,
                    api=direct.json()["rows"][0]["components"][0],
                    sdk=actual,
                    absolute_error=abs(actual - expected),
                    relative_tolerance=2e-11,
                    basis="Affine .4 tip force + .6 UDL with common .002m support baseline"
                    if frame_case
                    else "F L / (E t b), uniaxial plane-stress patch",
                )
                receipt.write_text(json.dumps(evidence, indent=2) + "\n")
            revision = api.get(
                f"/api/v1/projects/{project}/revisions/{evidence['revisionId']}", headers=http[1][0]
            ).json()
            if dimension == 3:
                source = json.loads(revision["source_document"])
                assert revision["library_snapshot"] == source["library"]
                assert len(source["library"]["sections"]) > 1
                assert len(revision["canonical_model"]["sections"]) == 1
                assert revision["metadata"]["source_profile"] == "frontend-fea3d-workspace-v1"
        assert evidence["displayUY"] == pytest.approx(expected, rel=2e-6)
        assert not failures
    finally:
        stop.set()
        if server.started:
            with FEAClient(origin, http[1][0]["Authorization"].removeprefix("Bearer ")) as sdk:
                for job in sdk.jobs(project):
                    if job.state not in {"succeeded", "cancelled", "failed"}:
                        sdk.cancel(project, job.job_id)
        worker.join(timeout=130)
        server.should_exit = True
        thread.join(timeout=5)
        listener.close()
        assert not worker.is_alive() and not thread.is_alive(), "Temporary services must stop"
