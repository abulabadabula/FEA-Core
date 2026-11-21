"""Built result controls, actual CLI export workers, downloads, resume and revocation."""

import json
import os
import shutil
import socket
import subprocess
import threading
import time

import pytest
import uvicorn
from sqlalchemy import update

from fea_backend.api.app import create_app
from fea_backend.domain.queries import ResultQuery
from fea_backend.infrastructure.db.mappings import MembershipRow
from fea_backend.sdk import FEAClient
from tests.evidence import completion_evidence
from tests.integration.db.r21_support import run_worker
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_r09_browser import file_hashes
from tests.integration.db.test_r21_mixed_exports import mixed_result as mixed_result
from tests.integration.db.test_r21_mixed_exports import registry as registry
from tests.integration.db.test_web_workspace import TestOnlySPA
from tests.r06_cases import BACKEND

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]


def test_result_exports_browser(http, pipeline, mixed_result, tmp_path, admin_engine):
    client, headers, _, original = http
    prefix, job_id, environment = mixed_result
    scope = pipeline[3][0]
    token = headers[0]["Authorization"][7:]
    name = "R21 frozen static export"
    assert client.patch(prefix, headers=headers[0], json={"name": name}).status_code == 200
    with FEAClient("http://127.0.0.1", token, transport=client._transport) as sdk:
        overview = sdk.summary(scope.project_id, job_id=job_id)
        rows = list(
            sdk.query_results(
                scope.project_id, overview.result_id, ResultQuery(field="member_force")
            )
        )
        component = rows[0].component_names[-1]
        filtered_rows = list(
            sdk.query_results(
                scope.project_id,
                overview.result_id,
                ResultQuery(
                    field="member_force",
                    case_ids=("case:r21_32",),
                    entity_ids=("frame:1",),
                    components=(component,),
                ),
            )
        )
    result = original.state.results.get(
        original.state.identity_provider.authenticate(token), scope.project_id, overview.result_id
    )
    fixture = tmp_path / "fixture.json"
    fixture.write_text(
        json.dumps(
            dict(
                job_id=str(job_id),
                result_id=str(overview.result_id),
                manifest_checksum=result.manifest_artifact.checksum,
                rows=[r.model_dump(mode="json") for r in rows],
                filtered_rows=[r.model_dump(mode="json") for r in filtered_rows],
                component=component,
            )
        ),
        encoding="utf-8",
    )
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
            log_config=None,
            access_log=False,
            timeout_graceful_shutdown=1,
            http="h11",
            ws="none",
        )
    )
    serving = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    requested, revoke = tmp_path / "jobs", tmp_path / "revoke"
    requested.write_text("", encoding="utf-8")
    stop, failures, workers = threading.Event(), [], []

    def process():
        handled = set()
        try:
            while not stop.wait(0.02):
                for task in requested.read_text(encoding="utf-8").splitlines():
                    if task and task not in handled:
                        outcome = run_worker(environment)
                        assert outcome["job_id"] == task
                        handled.add(task)
                        workers.append(outcome)
                if revoke.exists():
                    with admin_engine.begin() as connection:
                        connection.execute(
                            update(MembershipRow)
                            .where(
                                MembershipRow.tenant_id == scope.tenant_id,
                                MembershipRow.user_id == scope.principal_id,
                            )
                            .values(active=False)
                        )
                    return
        except Exception as exc:
            failures.append(str(exc))

    working = threading.Thread(target=process, daemon=True)
    receipt, screenshot = tmp_path / "browser.json", tmp_path / "browser.png"
    try:
        serving.start()
        working.start()
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        browser = subprocess.run(
            ["node", str(BACKEND / "scripts/browser_exports_acceptance.mjs")],
            env={
                **os.environ,
                "FEA_BROWSER_ORIGIN": origin,
                "FEA_BROWSER_PROJECT": str(scope.project_id),
                "FEA_BROWSER_PROJECT_NAME": name,
                "FEA_BROWSER_TENANT": str(scope.tenant_id),
                "FEA_BROWSER_TOKEN": token,
                "FEA_BROWSER_FIXTURE": str(fixture),
                "FEA_BROWSER_JOBS": str(requested),
                "FEA_BROWSER_REVOKE": str(revoke),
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
        assert not failures and len(workers) == 2
        assert source_hashes == file_hashes(BACKEND.parent / "frontend/src")
        assert build_hashes == file_hashes(dist)
        value = json.loads(receipt.read_text(encoding="utf-8"))
        value.update(
            frontend_source_sha256=source_hashes,
            frontend_build_sha256=build_hashes,
            worker_cli=workers,
        )
        receipt.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    finally:
        out = completion_evidence("R21")
        number = os.environ.get("FEA_R21_BROWSER_ROUND", "1")
        for path in (receipt, screenshot):
            if path.exists():
                shutil.copy2(path, out / ("browser-round" + number + path.suffix))
        stop.set()
        working.join(timeout=50)
        server.should_exit = True
        serving.join(timeout=5)
        listener.close()
        assert not working.is_alive() and not serving.is_alive()
