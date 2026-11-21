"""Built static viewer -> real TCP/PG/native worker CLI -> SDK/independent float64 probes."""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from uuid import UUID

import pytest
import uvicorn
from sqlalchemy import update

from fea_backend.api.app import create_app
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.queries import ResultQuery
from fea_backend.infrastructure.db.mappings import CredentialRow
from fea_backend.infrastructure.identity.tokens import token_digest
from fea_backend.preprocessing.importers import import_document
from fea_backend.sdk import FEAClient
from fea_backend.solvers.registry import production_registry
from tests.contracts.test_r06_surfaces import frontend_requests, imported
from tests.evidence import completion_evidence
from tests.integration.db.r05_support import submit
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_web_workspace import TestOnlySPA
from tests.r07_cases import BACKEND, document

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-2d", "native-plane-2d", "native-connected-3d"))


def model_for(kind):
    if kind == "plane-stress":
        return imported(kind)
    if kind == "building":
        value = import_document(json.dumps(document(kind)).encode(), "frontend-fea3d-workspace-v1")
        assert value.canonical_model is not None
        return value.canonical_model
    value = json.loads((BACKEND / "examples/canonical/cantilever.json").read_bytes())
    value["load_cases"].append(
        dict(
            id="case:reverse",
            kind="linear_static",
            patterns=[dict(pattern_id="pattern:1", factor=-0.5)],
        )
    )
    return CanonicalModel.model_validate(value)


def file_hashes(directory):
    return {
        p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in directory.rglob("*")
        if p.is_file()
    }


@pytest.mark.parametrize("kind", ["beam2d", "building", "plane-stress"])
def test_r09_real_static_viewer_probes_cancel_history_and_revocation(
    http, pipeline, registry, tmp_path, app_url, queue_engine, admin_engine, kind
):
    client, headers, _, original = http
    model = model_for(kind)
    prefix, revision = save(http, pipeline, model.model_dump(mode="json"))
    project = pipeline[3][0].project_id
    name = "R09 real viewer " + kind
    assert client.patch(prefix, headers=headers[0], json=dict(name=name)).status_code == 200
    request = frontend_requests([model], registry, tmp_path / "request.json")[0]
    environment = {
        **os.environ,
        "FEA_DATABASE_URL": app_url,
        "FEA_WORKER_DATABASE_URL": queue_engine.url.render_as_string(hide_password=False),
        "FEA_SOLVER_ALLOWLIST": json.dumps(
            [item.capabilities.engine for item in registry.available()]
        ),
        "FEA_DATA_DIR": str(original.state.settings.data_dir),
        "FEA_ARTIFACT_BACKEND": "local",
        "FEA_QUEUE_POLICY": original.state.settings.queue_policy.model_dump_json(),
        "FEA_WORKER_PROCESSES": "1",
        "FEA_BLAS_THREADS": "1",
    }
    jobs_created, workers = [], []
    for number in range(2):
        cases = (
            ["case:1", "case:reverse"]
            if kind == "beam2d" and number == 0
            else ["case:reverse" if kind == "beam2d" else "case:1"]
        )
        body = request.model_dump(mode="json")
        body["analysis"]["case_ids"] = cases
        planned = client.post(
            prefix + "/analysis-plans",
            headers=headers[0],
            json={"revision_id": revision, "request": body},
        )
        assert planned.status_code == 201, planned.text
        submitted, _ = submit(http, prefix, planned.json()["plan"], f"r09-{kind}-{number}")
        run = subprocess.run(
            [sys.executable, "-I", "-m", "fea_backend.workers", "--once"],
            env=environment,
            capture_output=True,
            text=True,
            timeout=45,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        assert run.returncode == 0, run.stdout + run.stderr
        outcome = json.loads(run.stdout)
        assert outcome == dict(status="processed", job_id=submitted.json()["job_id"])
        jobs_created.append(submitted.json()["job_id"])
        workers.append(outcome)

    dist = BACKEND.parent / "frontend/dist"
    before_sources = file_hashes(BACKEND.parent / "frontend/src")
    before_build = file_hashes(dist)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(32)
    port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    app = create_app(original.state.settings.model_copy(update={"allowed_origins": (origin,)}))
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
    serving = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    stop = threading.Event()
    revoke = tmp_path / "revoke"
    revoked = tmp_path / "revoked"
    token = headers[0]["Authorization"].removeprefix("Bearer ")
    failures = []

    def revoke_when_requested():
        try:
            while not stop.wait(0.02):
                if revoke.exists():
                    with admin_engine.begin() as conn:
                        conn.execute(
                            update(CredentialRow)
                            .where(CredentialRow.token_hash == token_digest(token))
                            .values(revoked_at=datetime.now(UTC))
                        )
                    revoked.write_text("done", encoding="utf-8")
                    return
        except Exception as error:
            failures.append(type(error).__name__)

    revoker = threading.Thread(target=revoke_when_requested, daemon=True)
    receipt, screenshot = tmp_path / "viewer.json", tmp_path / "viewer.png"
    serving.start()
    revoker.start()
    try:
        until = time.monotonic() + 10
        while not server.started and serving.is_alive() and time.monotonic() < until:
            time.sleep(0.01)
        assert server.started
        snapshots = []
        fields = ["nodal_translation"] + (
            ["member_displacement", "member_moment"] if kind != "plane-stress" else ["plane_stress"]
        )
        if kind == "building":
            fields.append("shell_surface_stress")
        with FEAClient(origin, token) as sdk:
            for job in jobs_created:
                overview = sdk.summary(project, job_id=UUID(job))
                assert overview.quality == "passed"
                values = {
                    field: [
                        row.model_dump(mode="json")
                        for row in sdk.query_results(
                            project, overview.result_id, ResultQuery(field=field, limit=200)
                        )
                    ]
                    for field in fields
                }
                if kind == "beam2d":
                    tip = next(
                        row for row in values["nodal_translation"] if row["entity_id"] == "node:2"
                    )
                    expected = -1000 * 3**3 / (3 * 200e9 * 8.33e-6)
                    if tip["case_id"] == "case:reverse":
                        expected *= -0.5
                    assert tip["components"][1] == pytest.approx(expected, rel=2e-11, abs=1e-12)
                snapshots.append(
                    dict(job_id=job, overview=overview.model_dump(mode="json"), fields=values)
                )
        data = tmp_path / "sdk.json"
        data.write_text(
            json.dumps(dict(kind=kind, model=model.model_dump(mode="json"), jobs=snapshots)),
            encoding="utf-8",
        )
        browser = subprocess.run(
            ["node", str(BACKEND / "scripts/browser_result_viewer_acceptance.mjs")],
            env={
                **os.environ,
                "FEA_BROWSER_ORIGIN": origin,
                "FEA_BROWSER_PROJECT": str(project),
                "FEA_BROWSER_PROJECT_NAME": name,
                "FEA_BROWSER_TENANT": str(pipeline[3][0].tenant_id),
                "FEA_BROWSER_TOKEN": token,
                "FEA_BROWSER_FIXTURE": str(data),
                "FEA_BROWSER_RECEIPT": str(receipt),
                "FEA_BROWSER_SCREENSHOT": str(screenshot),
                "FEA_BROWSER_REVOKE": str(revoke),
                "FEA_BROWSER_REVOKED": str(revoked),
            },
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        assert browser.returncode == 0, browser.stdout + browser.stderr + str(failures)
        evidence = json.loads(receipt.read_text(encoding="utf-8"))
        assert evidence["status"] == "passed" and not failures
        assert before_sources == file_hashes(BACKEND.parent / "frontend/src")
        assert before_build == file_hashes(dist)
        evidence.update(
            frontend_source_sha256=before_sources,
            frontend_build_sha256=before_build,
            worker_cli=workers,
            sdk=snapshots,
        )
        receipt.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    finally:
        out = completion_evidence("R09")
        round_name = os.environ.get("FEA_R09_BROWSER_ROUND", "1")
        for source, extension in ((receipt, "json"), (screenshot, "png")):
            if source.exists():
                shutil.copy2(source, out / f"browser-{kind}-round{round_name}.{extension}")
        stop.set()
        revoker.join(timeout=5)
        server.should_exit = True
        serving.join(timeout=5)
        listener.close()
        assert not serving.is_alive() and not revoker.is_alive()
