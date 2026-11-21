"""Actual installed production Worker refuses failed and corrupted modal dependencies."""

import json
import os
import subprocess
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select

from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.spectrum_waiting import SpectrumWaitingSubmission
from fea_backend.infrastructure.db.mappings import ArtifactRow, JobRow, ResultSetRow
from fea_backend.solvers.native.advanced3d.common import source_hash
from tests.evidence import completion_evidence
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry
from tests.integration.db.test_r11_modal import submit
from tests.integration.db.test_r13_resources import installed_runtime as installed_runtime
from tests.numerical.native3d.test_spectrum_quality import spectrum

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]
BACKEND = Path(__file__).resolve().parents[3]


def test_installed_dependency_failure_and_tamper(
    http,
    pipeline,
    app_url,
    queue_engine,
    admin_engine,
    tmp_path,
    installed_runtime,
):
    client, headers, worker, app = http
    prefix, _, plan, parent_job = submit(http, pipeline)
    parent = worker.tick()
    assert isinstance(parent, PublishedModalResult)
    # Queue the cancelled-parent case first, then the corrupted-result case.
    _, _, cancelled_plan, cancelled_parent = submit(http, pipeline, kind="installed-failed-parent")

    def waiting(plan, parent, key):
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

    failed_id = waiting(cancelled_plan, cancelled_parent, "installed-parent-cancel")
    assert (
        client.post(
            prefix + f"/analysis-jobs/{cancelled_parent['job_id']}/cancel", headers=headers[0]
        ).status_code
        == 200
    )
    tampered_id = waiting(plan, parent_job, "installed-parent-tamper")
    with admin_engine.connect() as conn:
        key = conn.scalar(
            select(ArtifactRow.storage_key).where(ArtifactRow.id == parent.raw_artifact.artifact_id)
        )
    source = app.state.artifacts.store.root / key
    original = source.read_bytes()
    environment = {
        **{k: v for k, v in os.environ.items() if not k.startswith("FEA_")},
        "FEA_PROFILE": "local",
        "FEA_DATABASE_URL": app_url,
        "FEA_WORKER_DATABASE_URL": queue_engine.url.render_as_string(hide_password=False),
        "FEA_SOLVER_ALLOWLIST": '["native-modal-3d"]',
        "FEA_DATA_DIR": str(app.state.settings.data_dir),
        "FEA_ARTIFACT_BACKEND": "local",
        "FEA_QUEUE_POLICY": app.state.settings.queue_policy.model_dump_json(),
        "FEA_WORKER_PROCESSES": "1",
        "FEA_BLAS_THREADS": "1",
    }
    receipt = tmp_path / "installed-failures.json"
    evidence = completion_evidence("R14")
    try:
        source.write_bytes(b"owned synthetic modal raw deliberately corrupted")
        result = subprocess.run(
            [
                installed_runtime,
                "-I",
                str(BACKEND / "scripts/qualify_r14_worker.py"),
                "--expected-source",
                source_hash(),
                "--ticks",
                "2",
                "--output",
                str(receipt),
            ],
            cwd=tmp_path,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        (evidence / "worker.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        source.write_bytes(original)
    ids = [UUID(failed_id), UUID(tampered_id)]
    with admin_engine.connect() as conn:
        rows = conn.execute(
            select(
                JobRow.id, JobRow.state, JobRow.error_code, JobRow.reserved_ms, JobRow.task_output
            ).where(JobRow.id.in_(ids))
        ).all()
        observed = {str(row.id): row for row in rows}
        assert observed[failed_id].error_code == "SPECTRUM_DEPENDENCY_FAILED"
        assert observed[tampered_id].error_code == "ARTIFACT_CORRUPT"
        assert all(
            row.state == "failed" and row.reserved_ms == 0 and row.task_output is None
            for row in rows
        )
        assert conn.scalar(select(ResultSetRow.id).where(ResultSetRow.job_id.in_(ids))) is None
        assert (
            conn.scalar(
                select(ArtifactRow.id).where(
                    ArtifactRow.job_id.in_(ids), ArtifactRow.state == "published"
                )
            )
            is None
        )
    for job_id in ids:
        response = client.post(
            prefix + f"/spectrum-jobs/{job_id}/peaks", headers=headers[0], json={}
        )
        assert response.status_code != 200
    result = json.loads(receipt.read_text(encoding="utf-8"))
    result.update(
        cases={failed_id: "SPECTRUM_DEPENDENCY_FAILED", tampered_id: "ARTIFACT_CORRUPT"},
        no_published_artifacts=True,
        no_static_results=True,
        reservations_refunded=True,
    )
    (evidence / "installed-failures.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
