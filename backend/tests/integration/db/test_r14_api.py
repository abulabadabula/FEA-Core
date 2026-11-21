"""Reviewed HTTP/SDK -> durable spectrum Worker -> protected float64 scalar pages."""

from threading import Event

import pytest
from sqlalchemy import select, update

from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.modal import ModalReferenceQuery
from fea_backend.domain.serialization import contract_hash
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery
from fea_backend.domain.spectrum_exchange import SpectrumExchange
from fea_backend.domain.spectrum_queries import SpectrumPeakQuery, SpectrumSubmission
from fea_backend.infrastructure.db.mappings import ArtifactRow, MembershipRow
from fea_backend.infrastructure.db.spectrum import PostgresSpectrumPublisher
from fea_backend.sdk import FEAClient, SDKError
from fea_backend.workers.runner.spectrum_task import SpectrumRunner
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import network as network
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry
from tests.integration.db.test_r11_modal import submit
from tests.numerical.native3d.test_spectrum_quality import spectrum

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def test_public_spectrum_http_worker_and_sdk(http, pipeline, jobs, network, admin_engine, tmp_path):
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
    bad = body.model_dump(mode="json")
    bad["expected_review_hash"] = "sha256:" + "0" * 64
    denied = client.post(
        base + "/spectrum-jobs",
        headers={**headers[0], "Idempotency-Key": "spectrum-bad-review"},
        json=bad,
    )
    assert denied.status_code == 409, denied.text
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
    with FEAClient(
        str(network[0].base_url).rstrip("/"), headers[0]["Authorization"].removeprefix("Bearer ")
    ) as sdk:
        value = sdk.submit_spectrum(project, parent.result_id, body, "spectrum-api-0001")
        assert value.job.state == "queued" and value.output is None
        assert (
            sdk.submit_spectrum(project, parent.result_id, body, "spectrum-api-0001").job.job_id
            == value.job.job_id
        )
        url = prefix + f"/spectrum-jobs/{value.job.job_id}"
        assert client.post(url + "/peaks", headers=headers[0], json={}).status_code == 409
        assert client.get(url + "/exchange", headers=headers[0]).status_code == 409
        assert worker.tick().state == "succeeded"
        result = sdk.spectrum_status(project, value.job.job_id)
        assert result.output is not None
        exported = client.get(url + "/exchange", headers=headers[0])
        assert exported.status_code == 200, exported.text
        assert exported.headers["Cache-Control"] == "private, no-store"
        assert int(exported.headers["Content-Length"]) == len(exported.content)
        assert exported.headers["Accept-Ranges"] == "none"
        exchange = SpectrumExchange.model_validate_json(exported.content)
        assert exchange.metadata.source == result
        assert exchange.receipt.raw.result.settings == query.settings
        assert not exchange.metadata.simultaneous_signed_vector
        metadata = sdk.spectrum_export_metadata(project, value.job.job_id)
        assert metadata == exchange.metadata
        destination = tmp_path / "statistical-spectrum.json"
        assert sdk.download_spectrum(project, value.job.job_id, destination) == destination
        assert destination.read_bytes() == exported.content
        with pytest.raises(SDKError, match="SDK_DESTINATION_EXISTS"):
            sdk.download_spectrum(project, value.job.job_id, destination)
        assert destination.read_bytes() == exported.content
        assert client.get(url + "/exchange", headers=headers[2]).status_code == 404
        assert client.get(url + "/export-metadata", headers=headers[2]).status_code == 404
        assert (
            client.get(url + "/exchange", headers={**headers[0], "Range": "bytes=0-10"}).status_code
            == 422
        )
        offset = 0
        rows = []
        while True:
            page = sdk.spectrum_peaks(
                project, value.job.job_id, SpectrumPeakQuery(offset=offset, limit=17)
            )
            assert not page.simultaneous_signed_vector
            assert page.settings == query.settings and page.direction_mass_ratios == pytest.approx(
                (1.0,)
            )
            rows.extend(page.rows)
            if page.next_offset is None:
                break
            offset = page.next_offset
        fy = next(
            r.peak
            for r in rows
            if (r.channel.field, r.channel.component) == ("support_resultant", "FY")
        )
        assert fy == pytest.approx(2000)
        assert client.get(url, headers=headers[2]).status_code == 404
        assert (
            client.post(url + "/peaks", headers=headers[0], json={"limit": 201}).status_code == 422
        )
        response = client.post(url + "/peaks", headers=headers[0], json={"limit": 1})
        assert response.headers["Cache-Control"] == "private, no-store"
        with admin_engine.connect() as conn:
            storage_key = conn.scalar(
                select(ArtifactRow.storage_key).where(
                    ArtifactRow.id == result.output.artifact.artifact_id
                )
            )
        assert storage_key is not None
        store_path = app.state.artifacts.store.root / storage_key
        original_bytes = store_path.read_bytes()
        try:
            store_path.write_bytes(b"tampered")
            corrupt = client.get(url + "/exchange", headers=headers[0])
            assert corrupt.status_code == 503 and corrupt.json()["code"] == "ARTIFACT_CORRUPT"
            rejected = tmp_path / "corrupt-spectrum.json"
            with pytest.raises(SDKError):
                sdk.download_spectrum(project, value.job.job_id, rejected)
            assert not rejected.exists()
        finally:
            store_path.write_bytes(original_bytes)
        with admin_engine.begin() as conn:
            conn.execute(
                update(MembershipRow)
                .where(
                    MembershipRow.tenant_id == pipeline[3][0].tenant_id,
                    MembershipRow.user_id == pipeline[3][0].principal_id,
                )
                .values(active=False)
            )
        assert client.get(url + "/exchange", headers=headers[0]).status_code in (401, 403, 404)
        assert client.post(url + "/peaks", headers=headers[0], json={}).status_code in (
            401,
            403,
            404,
        )
