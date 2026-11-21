"""Real modal UI to spectrum queue, production Worker CLI and scalar peak UI."""

import json
import math
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

import pytest
import uvicorn
from sqlalchemy import func, select

from fea_backend.api.app import create_app
from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.application.result_queries.spectra import SpectrumService
from fea_backend.domain.execution import PublishedModalResult
from fea_backend.infrastructure.db.exports import PostgresExportPublisher
from fea_backend.infrastructure.db.mappings import JobRow
from fea_backend.infrastructure.db.spectrum import PostgresSpectrumPublisher
from fea_backend.sdk import FEAClient
from fea_backend.workers.runner.spectrum_csv_task import SpectrumCSVRunner
from fea_backend.workers.runner.spectrum_task import SpectrumRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import registry as registry
from tests.integration.db.test_web_workspace import TestOnlySPA
from tests.r05_cases import BACKEND, document

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]


@pytest.mark.parametrize(
    "workflow", ["ordinary", "recovery", "history", "project", "export", "csv", "map", "wait"]
)
def test_r14_real_spectrum_ui_and_worker(
    http, pipeline, jobs, tmp_path, app_url, queue_engine, admin_engine, workflow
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

    if workflow in {"history", "project", "export", "csv", "map", "wait"}:
        http[2].spectrum_runner = SpectrumRunner(
            jobs[1],
            http[3].state.jobs,
            http[3].state.artifacts,
            ModalQueries(http[3].state.results, http[3].state.artifacts),
            PostgresSpectrumPublisher(jobs[1]),
            tmp_path / "history-worker",
            stop,
        )

    if workflow == "csv":
        http[2].spectrum_export_runner = SpectrumCSVRunner(
            jobs[1],
            http[3].state.jobs,
            http[3].state.artifacts,
            SpectrumService(
                http[3].state.jobs, ModalQueries(http[3].state.results, http[3].state.artifacts)
            ),
            PostgresExportPublisher(jobs[1]),
            tmp_path / "csv-worker",
            stop,
        )

    def work():
        try:
            processed = 0
            while not stop.wait(0.05):
                if start.exists():
                    start.unlink()
                    if workflow in {"history", "project", "export", "csv", "map", "wait"}:
                        value = http[2].tick()
                        if processed == 0:
                            assert isinstance(value, PublishedModalResult)
                        else:
                            assert value.state == "succeeded"
                        worker_evidence.update(
                            exit_code=0, status="processed", job_id=str(value.job_id)
                        )
                        (tmp_path / "worker.json").write_text(
                            json.dumps(worker_evidence), encoding="utf-8"
                        )
                        processed += 1
                        if processed == (3 if workflow == "csv" else 2):
                            return
                        continue
                    result = subprocess.run(
                        [
                            sys.executable,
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
                    processed += 1
                    if processed == (3 if workflow == "csv" else 2):
                        return
        except BaseException as exc:
            failures.append(getattr(exc, "code", type(exc).__name__))

    worker = threading.Thread(target=work, daemon=True)
    project = pipeline[3][0].project_id
    name = "R14 synthetic spectrum browser"
    prefix = f"/api/v1/projects/{project}"
    assert http[0].patch(prefix, headers=http[1][0], json=dict(name=name)).status_code == 200
    receipt = tmp_path / "browser.json"
    screenshot = tmp_path / "browser.png"
    token = http[1][0]["Authorization"].removeprefix("Bearer ")
    env = {
        **os.environ,
        "FEA_BROWSER_ORIGIN": origin,
        "FEA_BROWSER_PROJECT": str(project),
        "FEA_BROWSER_PROJECT_NAME": name,
        "FEA_BROWSER_TENANT": str(pipeline[3][0].tenant_id),
        "FEA_BROWSER_TOKEN": token,
        "FEA_BROWSER_FIXTURE": str(tmp_path / "source.json"),
        "FEA_BROWSER_START_WORKER": str(start),
        "FEA_BROWSER_RECEIPT": str(receipt),
        "FEA_BROWSER_SCREENSHOT": str(screenshot),
    }
    (tmp_path / "source.json").write_text(json.dumps(document(3)), encoding="utf-8")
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
                        "browser_spectrum_waiting_acceptance.mjs"
                        if workflow == "wait"
                        else "browser_spectrum_map_acceptance.mjs"
                        if workflow == "map"
                        else "browser_spectrum_csv_acceptance.mjs"
                        if workflow == "csv"
                        else "browser_spectrum_export_acceptance.mjs"
                        if workflow == "export"
                        else "browser_spectrum_project_acceptance.mjs"
                        if workflow == "project"
                        else "browser_spectrum_history_acceptance.mjs"
                        if workflow == "history"
                        else "browser_spectrum_recovery_acceptance.mjs"
                        if workflow == "recovery"
                        else "browser_spectrum_acceptance.mjs"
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
        assert worker_evidence == dict(
            exit_code=0,
            status="processed",
            job_id=evidence["csvJobId"] if workflow == "csv" else evidence["spectrumJobId"],
        )
        evidence[
            "worker_dispatch"
            if workflow in {"history", "project", "export", "csv", "map", "wait"}
            else "worker_cli"
        ] = worker_evidence
        if workflow in {"history", "project", "export", "csv", "map", "wait"}:
            evidence["dispatcher"] = "Worker.tick fixture with real bounded native subprocesses"
        expected = [
            math.sqrt(k / 1000) / (2 * math.pi)
            for k in (3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27, 200e9 * 0.01 / 3)
        ]
        assert evidence["frequencies"] == pytest.approx(expected, rel=1e-10)
        evidence["analytical_frequencies"] = expected
        assert evidence["baseFY"] == pytest.approx(2000, rel=1e-10)
        assert evidence["massEditClearsSpectrum"] and evidence["spectrumEditInvalidates"]
        if workflow == "recovery":
            assert evidence["sameJobRecoveredAfterLostResponse"]
            assert evidence["draftRestoredWithoutReview"]
        if workflow == "history":
            assert evidence["serverHistoryRestored"]
            assert evidence["historySelectionSurvivesReload"] and evidence["historyNoSolve"]
            assert evidence["wrongDescriptorRequests"] == 0
        if workflow == "project":
            assert evidence["projectUndoRedo"] and evidence["projectJsonRoundtrip"]
            assert evidence["projectReload"] and evidence["projectLoadedIntoRequest"]
            saved = http[0].get(prefix + "/revisions/" + evidence["revisionId"], headers=http[1][0])
            assert saved.status_code == 200
            assert saved.json()["canonical_model"]["metadata"]["spectrum_definitions"] == [
                evidence["projectDefinition"]
            ]
            evidence["projectRevisionMetadata"] = True
        if workflow == "wait":
            assert evidence["waitingRecovered"] and evidence["waitingHistory"]
            assert evidence["waitingCancelled"]
            assert evidence["waitingDraftRestored"] and evidence["waitingBeforeParent"]
        if workflow == "map":
            assert evidence["statisticalMap"] and evidence["mapProbe"] and evidence["editClearsMap"]
        if workflow == "csv":
            assert evidence["spectrumCSVDownloaded"] and evidence["csvReloadRecovered"]
        if workflow == "export":
            assert evidence["spectrumExchangeDownloaded"] and evidence["exportMetadataPreserved"]
        if workflow in {"recovery", "history", "project", "export", "csv", "map", "wait"}:
            with admin_engine.connect() as connection:
                count = connection.scalar(
                    select(func.count())
                    .select_from(JobRow)
                    .where(JobRow.project_id == project, JobRow.kind == "response_spectrum")
                )
            assert count == (2 if workflow == "wait" else 1)
            if workflow == "wait":
                cancelled_job = http[0].get(
                    prefix + "/analysis-jobs/" + evidence["cancelledWaitingJobId"],
                    headers=http[1][0],
                )
                assert cancelled_job.status_code == 200
                assert (
                    cancelled_job.json()["state"] == "cancelled"
                    and cancelled_job.json()["reserved_ms"] == 0
                )
            evidence["noDuplicateSpectrumJobs"] = True
        if workflow == "csv":
            with admin_engine.connect() as connection:
                assert (
                    connection.scalar(
                        select(func.count())
                        .select_from(JobRow)
                        .where(JobRow.project_id == project, JobRow.kind == "spectrum_export")
                    )
                    == 1
                )
            evidence["noDuplicateCSVJobs"] = True
        receipt.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    finally:
        out = completion_evidence("R14")
        for source, extension in (
            (receipt, "json"),
            (receipt.with_name("spectrum-export.json"), "exchange.json"),
            (screenshot, "png"),
            (receipt.with_name("spectrum.csv"), "csv"),
            (screenshot.with_stem("browser-project"), "project.png"),
        ):
            if source.is_file():
                shutil.copy2(source, out / f"browser-spectrum.{extension}")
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
