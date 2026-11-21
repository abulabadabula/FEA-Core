"""Audited installed Worker factory/CLI -> deferred spectrum -> protected CSV."""

import csv
import io
import json
import os
import subprocess
from pathlib import Path
from uuid import UUID

import pytest

from fea_backend.domain.spectrum_csv import SpectrumCSVMetadata
from fea_backend.domain.spectrum_exchange import SpectrumExchange
from fea_backend.domain.spectrum_exports import SpectrumCSVRequest
from fea_backend.domain.spectrum_queries import SpectrumPeakQuery
from fea_backend.domain.spectrum_waiting import SpectrumWaitingSubmission
from fea_backend.sdk import FEAClient
from fea_backend.solvers.native.advanced3d.common import source_hash
from tests.evidence import completion_evidence
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import network as network
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry
from tests.integration.db.test_r11_modal import submit
from tests.integration.db.test_r13_resources import installed_runtime as installed_runtime
from tests.numerical.native3d.test_spectrum_quality import spectrum

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]
BACKEND = Path(__file__).resolve().parents[3]


def test_installed_waiting_spectrum_and_csv(
    http,
    pipeline,
    network,
    app_url,
    queue_engine,
    tmp_path,
    installed_runtime,
):
    _, headers, _, app = http
    _, _, plan, parent = submit(http, pipeline)
    project = pipeline[3][0].project_id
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
    out = completion_evidence("R14")
    with FEAClient(
        str(network[0].base_url).rstrip("/"), headers[0]["Authorization"].removeprefix("Bearer ")
    ) as sdk:
        waiting = sdk.submit_waiting_spectrum(
            project,
            UUID(parent["job_id"]),
            SpectrumWaitingSubmission(
                expected_plan_hash=plan["plan_hash"],
                settings=spectrum(),
                wall_time_seconds=30,
                memory_mib=512,
            ),
            "installed-waiting-0001",
        )
        assert waiting.resolved is None and waiting.job.attempt_count == 0
        receipt = tmp_path / "installed-worker.json"
        result = subprocess.run(
            [
                installed_runtime,
                "-I",
                str(BACKEND / "scripts/qualify_r14_current_worker.py"),
                "--expected-source",
                source_hash(),
                "--ticks",
                "2",
                "--output",
                str(receipt),
            ],
            env=environment,
            cwd=tmp_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        (out / "installed-worker.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        assert result.returncode == 0, result.stdout + result.stderr
        evidence = json.loads(receipt.read_text(encoding="utf-8"))
        assert [r["job_id"] for r in evidence["records"]] == [
            parent["job_id"],
            str(waiting.job.job_id),
        ]
        status = sdk.spectrum_dependency_status(project, waiting.job.job_id)
        assert status.job.state == "succeeded" and status.resolved and status.output
        assert status.resolved.query == waiting.dependency.query
        page = sdk.spectrum_peaks(project, waiting.job.job_id, SpectrumPeakQuery(limit=100))
        fy = next(
            r.peak
            for r in page.rows
            if r.channel.field == "support_resultant" and r.channel.component == "FY"
        )
        assert fy == pytest.approx(2000, rel=1e-10)
        exchange_path = tmp_path / "installed-spectrum.json"
        sdk.download_spectrum(project, waiting.job.job_id, exchange_path)
        exchange = SpectrumExchange.model_validate_json(exchange_path.read_bytes())
        assert exchange.receipt.frozen.modal.runtime_source_hash == source_hash()
        csv_job = sdk.submit_spectrum_csv(
            project,
            waiting.job.job_id,
            SpectrumCSVRequest(expected_receipt_checksum=status.output.artifact.checksum),
            "installed-csv-0001",
        )
        cli = subprocess.run(
            [installed_runtime, "-I", "-m", "fea_backend.workers", "--once"],
            env=environment,
            cwd=tmp_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        (out / "installed-cli.log").write_text(cli.stdout + cli.stderr, encoding="utf-8")
        assert cli.returncode == 0, cli.stdout + cli.stderr
        processed = [json.loads(line) for line in cli.stdout.splitlines() if line.startswith("{")]
        assert processed[-1]["job_id"] == str(csv_job.job.job_id)
        csv_status = sdk.spectrum_export_status(project, csv_job.job.job_id)
        assert csv_status.job.state == "succeeded" and csv_status.output
        target = tmp_path / "installed-spectrum.csv"
        sdk.download_artifact(
            project, csv_status.output.artifact.artifact_id, target, max_bytes=16777216
        )
        rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"), newline="")))
        parts = [json.loads(r["metadata_json"]) for r in rows if r["record_type"] == "metadata"]
        metadata = SpectrumCSVMetadata.model_validate_json("".join(p["text"] for p in parts))
        assert metadata.export_job_id == csv_job.job.job_id
        peaks = [r for r in rows if r["record_type"] == "peak"]
        assert len(peaks) == csv_status.output.conversion.rows == 54
        assert metadata.source == exchange.metadata
        for i, row in enumerate(peaks):
            assert json.loads(row["peak"]) == exchange.receipt.raw.result.peaks[i]
        (out / "installed-worker.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        (out / "waiting-status.json").write_text(status.model_dump_json(indent=2), encoding="utf-8")
        (out / "csv-status.json").write_text(csv_status.model_dump_json(indent=2), encoding="utf-8")
        (out / "installed-spectrum.json").write_bytes(exchange_path.read_bytes())
        (out / "installed-spectrum.csv").write_bytes(target.read_bytes())
