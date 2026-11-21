"""Actual scoped HTTP/SDK -> leased isolated CSV -> fenced private artifact."""

import csv
import io
import json
from threading import Event

import pytest
from sqlalchemy import select, update

from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.application.result_queries.spectra import SpectrumService
from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.modal import ModalReferenceQuery
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.domain.spectrum_csv import SpectrumCSVMetadata
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery
from fea_backend.domain.spectrum_exports import SpectrumCSVRequest
from fea_backend.domain.spectrum_queries import SpectrumSubmission
from fea_backend.errors import BackendError
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.exports import PostgresExportPublisher
from fea_backend.infrastructure.db.mappings import JobRow, MembershipRow
from fea_backend.infrastructure.db.spectrum import PostgresSpectrumPublisher
from fea_backend.sdk import FEAClient, SDKError
from fea_backend.workers.runner.spectrum_csv_task import SpectrumCSVRunner
from fea_backend.workers.runner.spectrum_task import SpectrumRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import network as network
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry
from tests.integration.db.test_r11_modal import submit
from tests.numerical.native3d.test_spectrum_quality import spectrum

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def test_spectrum_csv_queue_sdk_publication(http, pipeline, jobs, network, admin_engine, tmp_path):
    client, headers, worker, app = http
    prefix, _, payload, _ = submit(http, pipeline)
    parent = worker.tick()
    assert isinstance(parent, PublishedModalResult)
    plan = AnalysisPlan.model_validate(payload)
    frozen = plan.execution.modal
    query = SpectrumDependencyQuery(
        settings=spectrum(),
        modal=ModalReferenceQuery(
            revision_id=parent.revision_id,
            input=frozen.analysis,
            input_hash=contract_hash(frozen),
            mass_hash=frozen.mass_hash,
            dependency_hash=frozen.modal_dependency_hash,
            compiled_hash=frozen.compiled_hash,
            mesh_hash=None,
            implementation_hash=frozen.runtime_source_hash,
        ),
    )
    base = prefix + f"/results/{parent.result_id}"
    review = client.post(
        base + "/spectrum-dependency", headers=headers[0], json=query.model_dump(mode="json")
    )
    assert review.status_code == 200, review.text
    body = SpectrumSubmission(
        query=query,
        expected_review_hash=review.json()["review_hash"],
        wall_time_seconds=30,
        memory_mib=512,
    )
    project = pipeline[3][0].project_id
    worker.spectrum_runner = SpectrumRunner(
        jobs[1],
        app.state.jobs,
        app.state.artifacts,
        ModalQueries(app.state.results, app.state.artifacts),
        PostgresSpectrumPublisher(jobs[1]),
        tmp_path / "worker",
        Event(),
    )
    worker.spectrum_export_runner = SpectrumCSVRunner(
        jobs[1],
        app.state.jobs,
        app.state.artifacts,
        SpectrumService(app.state.jobs, ModalQueries(app.state.results, app.state.artifacts)),
        PostgresExportPublisher(jobs[1]),
        tmp_path / "csv-worker",
        Event(),
    )
    with FEAClient(
        str(network[0].base_url).rstrip("/"), headers[0]["Authorization"].removeprefix("Bearer ")
    ) as sdk:
        source = sdk.submit_spectrum(project, parent.result_id, body, "csv-spectrum-source")
        assert worker.tick().state == "succeeded"
        source = sdk.spectrum_status(project, source.job.job_id)
        request = SpectrumCSVRequest(expected_receipt_checksum=source.output.artifact.checksum)
        path = prefix + f"/spectrum-jobs/{source.job.job_id}/exports"
        wrong = request.model_copy(update={"expected_receipt_checksum": "sha256:" + "0" * 64})
        assert (
            client.post(
                path,
                json=wrong.model_dump(mode="json"),
                headers={**headers[0], "Idempotency-Key": "csv-wrong-source"},
            ).status_code
            == 409
        )
        assert (
            client.post(
                path,
                json=request.model_dump(mode="json"),
                headers={**headers[2], "Idempotency-Key": "csv-wrong-scope"},
            ).status_code
            == 404
        )
        queued = sdk.submit_spectrum_csv(project, source.job.job_id, request, "csv-durable-key")
        assert queued.job.kind == "spectrum_export" and queued.output is None
        assert queued.source.source_job_id == source.job.job_id
        assert queued.source.source_result_id == parent.result_id
        assert (
            sdk.submit_spectrum_csv(
                project, source.job.job_id, request, "csv-durable-key"
            ).job.job_id
            == queued.job.job_id
        )
        with admin_engine.connect() as conn:
            stored = (
                conn.execute(select(JobRow).where(JobRow.id == queued.job.job_id)).mappings().one()
            )
            assert stored["source_job_id"] == source.job.job_id
            assert stored["source_result_id"] == parent.result_id
            assert (stored["wall_ms"], stored["memory_mib"], stored["max_attempts"]) == (
                30000,
                256,
                1,
            )
        # No actor may manufacture terminal CSV success without its committed artifact/attempt.
        with pytest.raises(BackendError), jobs[1].transaction() as session:
            session.execute(
                update(JobRow)
                .where(JobRow.id == queued.job.job_id)
                .values(state="succeeded", task_output={"version": "fea-spectrum-export-output/1"})
            )
        with pytest.raises(BackendError), jobs[1].transaction() as session:
            session.execute(
                update(JobRow)
                .where(JobRow.id == queued.job.job_id)
                .values(task_output={"version": "fea-spectrum-export-output/1"})
            )
        retained = client.delete(prefix + f"/results/{parent.result_id}", headers=headers[0])
        assert (
            retained.status_code == 422 and retained.json()["code"] == "DB_CONSTRAINT_VIOLATION"
        ), retained.text
        # A cancelled queued conversion refunds its reservation without an artifact.
        cancelled = sdk.submit_spectrum_csv(
            project, source.job.job_id, request, "csv-cancelled-key"
        )
        response = client.post(
            prefix + f"/analysis-jobs/{cancelled.job.job_id}/cancel", headers=headers[0]
        )
        assert response.status_code == 200, response.text
        assert sdk.spectrum_export_status(project, cancelled.job.job_id).job.state == "cancelled"
        outcome = worker.tick()
        assert outcome.state == "succeeded", outcome
        status = sdk.spectrum_export_status(project, queued.job.job_id)
        assert status.output and status.output.conversion.export_job_id == queued.job.job_id
        assert status.output.conversion.source_receipt_checksum == request.expected_receipt_checksum
        artifact = status.output.artifact
        destination = tmp_path / "spectrum.csv"
        sdk.download_artifact(project, artifact.artifact_id, destination, max_bytes=16777216)
        data = destination.read_bytes()
        assert digest(data) == artifact.checksum
        records = list(csv.DictReader(io.StringIO(data.decode(), newline="")))
        parts = [json.loads(r["metadata_json"]) for r in records if r["record_type"] == "metadata"]
        metadata = SpectrumCSVMetadata.model_validate_json("".join(p["text"] for p in parts))
        assert metadata.export_job_id == queued.job.job_id
        assert metadata.export_attempt_id == status.output.conversion.export_attempt_id
        assert metadata.source == status.source.source
        assert not metadata.simultaneous_signed_vector
        peaks = [r for r in records if r["record_type"] == "peak"]
        assert len(peaks) == status.output.conversion.rows == 54
        fy = next(
            json.loads(r["peak"])
            for r in peaks
            if json.loads(r["field"]) == "support_resultant" and json.loads(r["component"]) == "FY"
        )
        assert fy == pytest.approx(2000, rel=1e-10)
        running_cancel = sdk.submit_spectrum_csv(
            project, source.job.job_id, request, "csv-running-cancel"
        )
        publisher = worker.spectrum_export_runner.publisher
        original_publish = publisher.publish
        staged = []

        def cancel_before_publish(token, check, artifact, output):
            staged.append(artifact.artifact_id)
            response = client.post(
                prefix + f"/analysis-jobs/{token.job_id}/cancel", headers=headers[0]
            )
            assert response.status_code == 200
            return original_publish(token, check, artifact, output)

        publisher.publish = cancel_before_publish
        try:
            assert worker.tick().state == "cancelled"
        finally:
            publisher.publish = original_publish
        assert sdk.spectrum_export_status(project, running_cancel.job.job_id).output is None
        assert len(staged) == 1
        assert (
            client.get(prefix + f"/artifacts/{staged[0]}/download", headers=headers[0]).status_code
            == 404
        )
        failed = sdk.submit_spectrum_csv(
            project, source.job.job_id, request, "csv-filesystem-failure"
        )
        directory = worker.spectrum_export_runner.directory
        blocked = tmp_path / "blocked-directory"
        blocked.write_bytes(b"existing user file")
        worker.spectrum_export_runner.directory = blocked
        try:
            failed_outcome = worker.tick()
            assert (
                failed_outcome.state == "failed"
                and failed_outcome.error_code == "EXPORT_OUTPUT_INVALID"
            )
        finally:
            worker.spectrum_export_runner.directory = directory
        assert sdk.spectrum_export_status(project, failed.job.job_id).output is None
        assert blocked.read_bytes() == b"existing user file"
        with admin_engine.connect() as conn:
            cancelled_rows = conn.execute(
                select(JobRow.reserved_ms, JobRow.task_output).where(
                    JobRow.id.in_([cancelled.job.job_id, running_cancel.job.job_id])
                )
            ).all()
            assert cancelled_rows == [(0, None), (0, None)]
            refs = inventory(conn, app.state.artifacts.store.store_id, code="BACKUP_INVALID")
        assert refs.export_jobs == 4 and refs.export_outputs == 1
        status_path = prefix + f"/spectrum-exports/{queued.job.job_id}"
        assert client.get(status_path, headers=headers[2]).status_code == 404
        assert (
            client.get(status_path, headers=headers[0]).headers["Cache-Control"]
            == "private, no-store"
        )
        evidence = completion_evidence("R14")
        (evidence / "spectrum.csv").write_bytes(data)
        (evidence / "status.json").write_text(status.model_dump_json(indent=2), encoding="utf-8")
        (evidence / "references.json").write_text(refs.model_dump_json(indent=2), encoding="utf-8")
        with admin_engine.begin() as conn:
            conn.execute(
                update(MembershipRow)
                .where(
                    MembershipRow.tenant_id == pipeline[3][0].tenant_id,
                    MembershipRow.user_id == pipeline[3][0].principal_id,
                )
                .values(active=False)
            )
        with pytest.raises(SDKError):
            sdk.download_artifact(project, artifact.artifact_id, tmp_path / "revoked.csv")
        assert not (tmp_path / "revoked.csv").exists()
        with admin_engine.begin() as conn:
            conn.execute(
                update(MembershipRow)
                .where(
                    MembershipRow.tenant_id == pipeline[3][0].tenant_id,
                    MembershipRow.user_id == pipeline[3][0].principal_id,
                )
                .values(active=True)
            )
        assert (
            client.delete(prefix + f"/results/{parent.result_id}", headers=headers[0]).status_code
            == 204
        )
        assert (
            client.get(
                prefix + f"/artifacts/{artifact.artifact_id}/download", headers=headers[0]
            ).status_code
            == 404
        )
