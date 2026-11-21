"""Current installed backup/restore preserves spectrum references and rotates authority."""

import json
import os
import subprocess
from threading import Event

import pytest
from sqlalchemy import select

from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.application.result_queries.spectra import SpectrumService
from fea_backend.domain.spectrum_waiting import SpectrumWaitingSubmission
from fea_backend.infrastructure.db.exports import PostgresExportPublisher
from fea_backend.infrastructure.db.mappings import CredentialRow
from fea_backend.infrastructure.db.spectrum import PostgresSpectrumPublisher
from fea_backend.infrastructure.identity.admin import write_private_file
from fea_backend.infrastructure.identity.tokens import token_digest
from fea_backend.solvers.native.advanced3d.common import source_hash
from fea_backend.workers.runner.spectrum_csv_task import SpectrumCSVRunner
from fea_backend.workers.runner.spectrum_task import SpectrumRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry
from tests.integration.db.test_r11_modal import submit
from tests.integration.db.test_r13_resources import installed_runtime as installed_runtime
from tests.integration.db.test_r14_installed import BACKEND
from tests.integration.db.test_recovery import PG_BIN, empty_database
from tests.numerical.native3d.test_spectrum_quality import spectrum

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def test_installed_spectrum_restore_and_rotated_pending_authority(
    http,
    pipeline,
    jobs,
    admin_url,
    admin_engine,
    tmp_path,
    installed_runtime,
):
    client, headers, worker, app = http
    prefix, _, plan, parent = submit(http, pipeline)
    queries = ModalQueries(app.state.results, app.state.artifacts)
    worker.spectrum_runner = SpectrumRunner(
        jobs[1],
        app.state.jobs,
        app.state.artifacts,
        queries,
        PostgresSpectrumPublisher(jobs[1]),
        tmp_path / "spectrum",
        Event(),
    )
    worker.spectrum_export_runner = SpectrumCSVRunner(
        jobs[1],
        app.state.jobs,
        app.state.artifacts,
        SpectrumService(app.state.jobs, queries),
        PostgresExportPublisher(jobs[1]),
        tmp_path / "csv",
        Event(),
    )

    def waiting(key):
        response = client.post(
            prefix + f"/analysis-jobs/{parent['job_id']}/spectrum-dependencies",
            headers={**headers[0], "Idempotency-Key": key},
            json=SpectrumWaitingSubmission(
                expected_plan_hash=plan["plan_hash"],
                settings=spectrum(),
                wall_time_seconds=30,
                memory_mib=512,
            ).model_dump(mode="json"),
        )
        assert response.status_code == 202, response.text
        return response.json()["job"]["job_id"]

    spectrum_id = waiting("restore-completed-spectrum")
    worker.tick()
    assert worker.tick().state == "succeeded"
    status = client.get(prefix + f"/spectrum-jobs/{spectrum_id}", headers=headers[0]).json()
    exported = client.post(
        prefix + f"/spectrum-jobs/{spectrum_id}/exports",
        headers={**headers[0], "Idempotency-Key": "restore-completed-csv"},
        json={
            "format": "csv",
            "expected_receipt_checksum": status["output"]["artifact"]["checksum"],
        },
    )
    assert exported.status_code == 202, exported.text
    csv_id = exported.json()["job"]["job_id"]
    assert worker.tick().state == "succeeded"
    csv_status = client.get(prefix + f"/spectrum-exports/{csv_id}", headers=headers[0]).json()
    peaks = client.post(
        prefix + f"/spectrum-jobs/{spectrum_id}/peaks", headers=headers[0], json={"limit": 100}
    ).json()
    fy = next(
        r["peak"]
        for r in peaks["rows"]
        if r["channel"]["field"] == "support_resultant" and r["channel"]["component"] == "FY"
    )
    assert fy == pytest.approx(2000, rel=1e-10)
    pending = waiting("restore-unresolved-spectrum")
    token = headers[0]["Authorization"].removeprefix("Bearer ")
    with admin_engine.connect() as conn:
        credential = conn.scalar(
            select(CredentialRow.id).where(CredentialRow.token_hash == token_digest(token))
        )
    settings = app.state.settings
    with empty_database(admin_url) as target_url:
        config = {
            "source_url": admin_url,
            "target_url": target_url,
            "archive": str(tmp_path / "archive"),
            "destination": str(tmp_path / "restored"),
            "pg_bin": str(PG_BIN.resolve()),
            "credential_id": str(credential),
            "old_token": token,
            "prefix": prefix,
            "spectrum_id": spectrum_id,
            "csv_id": csv_id,
            "pending_id": pending,
            "csv_artifact_id": csv_status["output"]["artifact"]["artifact_id"],
            "csv_checksum": csv_status["output"]["artifact"]["checksum"],
            "expected_peaks": peaks,
            "expected_csv_status": csv_status,
            "settings": {
                "profile": "local",
                "data_dir": str(settings.data_dir),
                "solver_allowlist": ["native-modal-3d"],
                "artifact_backend": "local",
                "queue_policy": settings.queue_policy.model_dump(mode="json"),
                "artifact_max_bytes": settings.artifact_max_bytes,
                "analysis_wall_time_seconds": settings.analysis_wall_time_seconds,
                "analysis_memory_mib": settings.analysis_memory_mib,
                "analysis_max_dofs": settings.analysis_max_dofs,
            },
        }
        request = tmp_path / "private-restore-config.json"
        write_private_file(request, json.dumps(config))
        receipt = tmp_path / "installed-restore.json"
        result = subprocess.run(
            [
                installed_runtime,
                "-I",
                str(BACKEND / "scripts/qualify_spectrum_release_restore.py"),
                "--config",
                str(request),
                "--expected-source",
                source_hash(),
                "--output",
                str(receipt),
            ],
            env={k: v for k, v in os.environ.items() if not k.startswith("FEA_")},
            cwd=tmp_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        out = completion_evidence("R14")
        (out / "restore.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        assert result.returncode == 0, result.stdout + result.stderr
        value = json.loads(receipt.read_text(encoding="utf-8"))
        assert value["status"] == "passed"
        (out / "installed-restore.json").write_text(json.dumps(value, indent=2), encoding="utf-8")
    # Rotation and cancellation occurred in the target, never the source.
    assert client.get("/api/v1/auth/me", headers=headers[0]).status_code == 200
    unchanged = client.get(prefix + f"/spectrum-dependencies/{pending}", headers=headers[0])
    assert unchanged.status_code == 200 and unchanged.json()["job"]["state"] == "queued"
    assert unchanged.json()["job"]["reserved_ms"] == 30000
