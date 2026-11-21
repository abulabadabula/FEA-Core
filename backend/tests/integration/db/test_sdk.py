"""Actual SDK/TCP/PostgreSQL/Windows worker acceptance, no service doubles."""

import json

import httpx
import pytest
from sqlalchemy import select

from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.queries import ResultQuery
from fea_backend.infrastructure.db.mappings import JobRow
from fea_backend.sdk import FEAClient, SDKError
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_http_streams import network as network
from tests.integration.db.test_native_plans import native_request

pytestmark = pytest.mark.postgres


def client_for(network, http, **kwargs):
    return FEAClient(
        str(network[0].base_url).rstrip("/"),
        http[1][0]["Authorization"].removeprefix("Bearer "),
        **kwargs,
    )


def save(client, project, document, dimension, on_draft=None):
    binding = client.create_model(project, "SDK analytical model", dimension)
    text = json.dumps(document)
    publication = client.save_revision(
        project,
        binding.branch.branch_id,
        text,
        "canonical-si/1",
        branch_etag=binding.etag,
        on_draft=on_draft,
    )
    return binding, publication, text


@pytest.mark.windows_process
@pytest.mark.parametrize("dimension", [2, 3])
def test_sdk_real_save_plan_idempotent_wait_slice_manifest_download(
    network, http, pipeline, cantilever, tmp_path, admin_engine, dimension
):
    project = pipeline[3][0].project_id
    document = (
        cantilever
        if dimension == 2
        else CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json")
    )
    with client_for(network, http) as client:
        _, publication, _ = save(client, project, document, dimension)
        revision = publication.revision.revision_id
        assert client.validate(project, revision).compilation_ready
        plan = client.create_plan(project, revision, native_request())
        job = client.submit(project, plan, idempotency_key="sdk-analytic-request")
        assert (
            client.submit(project, plan, idempotency_key="sdk-analytic-request").job_id
            == job.job_id
        )
        with pytest.raises(SDKError, match="SDK_WAIT_TIMEOUT"):
            client.wait(project, job.job_id, timeout=0.05, poll_seconds=0.05)
        result = http[2].tick()
        assert isinstance(result, PublishedResult), result
        assert client.wait(project, job.job_id, timeout=5).state == "succeeded"
        overview = client.summary(project, job_id=job.job_id)
        assert overview.revision_id == revision and overview.quality == "passed"
        assert client.manifest(project, overview.result_id).plan_id == plan.plan.plan_id
        rows = list(
            client.query_results(
                project,
                overview.result_id,
                ResultQuery(field="nodal_translation", components=("UY",), limit=1),
            )
        )
        tip = next(
            row for row in rows if row.entity_id == ("node:2" if dimension == 2 else "node:j")
        )
        inertia = 8.33e-6 if dimension == 2 else 8e-6
        assert tip.components[0] == pytest.approx(-1000 * 3**3 / (3 * 200e9 * inertia), rel=2e-11)
        downloaded = client.download_artifact(
            project, result.fields_artifact.artifact_id, tmp_path / "fields.bin"
        )
        assert downloaded.stat().st_size == result.fields_artifact.byte_length
        with pytest.raises(SDKError, match="SDK_DESTINATION_EXISTS"):
            client.download_artifact(project, result.fields_artifact.artifact_id, downloaded)
        assert any(value.job_id == job.job_id for value in client.jobs(project))
        assert client.events(project, job.job_id).items[-1].state == "succeeded"
    with admin_engine.connect() as conn:
        assert (
            len(tuple(conn.scalars(select(JobRow.id).where(JobRow.plan_id == plan.plan.plan_id))))
            == 1
        )


def test_sdk_cas_conflict_retains_source_and_cancel_terminal(network, http, pipeline, cantilever):
    project = pipeline[3][0].project_id
    with client_for(network, http) as client:
        drafts = []
        binding, publication, text = save(client, project, cantilever, 2, drafts.append)
        with pytest.raises(SDKError) as conflict:
            client.save_revision(
                project,
                binding.branch.branch_id,
                text,
                "canonical-si/1",
                branch_etag=binding.etag,
                base_revision_id=publication.revision.revision_id,
                draft_id=drafts[-1].draft.draft_id,
                draft_etag=drafts[-1].etag,
                on_draft=drafts.append,
            )
        assert conflict.value.status == 412 and conflict.value.code == "PRECONDITION_FAILED"
        saved_again = client.save_revision(
            project,
            binding.branch.branch_id,
            text,
            "canonical-si/1",
            branch_etag=publication.etag,
            base_revision_id=publication.revision.revision_id,
            draft_id=drafts[-1].draft.draft_id,
            draft_etag=drafts[-1].etag,
        )
        assert saved_again.revision.base_revision_id == publication.revision.revision_id
        assert json.loads(text) == cantilever
        plan = client.create_plan(project, publication.revision.revision_id, native_request())
        job = client.submit(project, plan, idempotency_key="sdk-cancel-request")
        assert client.cancel(project, job.job_id).state == "cancelled"
        with pytest.raises(SDKError, match="JOB_CANCELLED"):
            client.wait(project, job.job_id)


def test_sdk_actual_lost_submit_ack_does_not_create_or_charge_twice(
    network, http, pipeline, cantilever, admin_engine
):
    class LostAcknowledgement(httpx.BaseTransport):
        def __init__(self):
            self.real = httpx.HTTPTransport()
            self.keys = []

        def handle_request(self, request):
            response = self.real.handle_request(request)
            if request.method == "POST" and request.url.path.endswith("/analysis-jobs"):
                self.keys.append(request.headers["Idempotency-Key"])
                if len(self.keys) == 1:
                    assert response.status_code == 202
                    response.close()  # Server committed; lose only the client acknowledgement.
                    raise httpx.ReadError("TEST_ONLY lost acknowledgement", request=request)
            return response

        def close(self):
            self.real.close()

    transport = LostAcknowledgement()
    project = pipeline[3][0].project_id
    with client_for(network, http, transport=transport) as client:
        _, publication, _ = save(client, project, cantilever, 2)
        plan = client.create_plan(project, publication.revision.revision_id, native_request())
        job = client.submit(project, plan, idempotency_key="sdk-lost-ack-request")
        assert job.state == "queued" and transport.keys == ["sdk-lost-ack-request"] * 2
    with admin_engine.connect() as conn:
        assert (
            len(tuple(conn.scalars(select(JobRow.id).where(JobRow.plan_id == plan.plan.plan_id))))
            == 1
        )


def test_sdk_scope_and_project_directory_are_real_authorized_calls(
    network, http, pipeline, cantilever
):
    project = pipeline[3][0].project_id
    with client_for(network, http) as client:
        created = client.create_project(pipeline[3][0].tenant_id, "SDK directory acceptance")
        assert created.project_id in {
            value.project_id for value in client.projects(created.tenant_id)
        }
        _, publication, _ = save(client, project, cantilever, 2)
        plan = client.create_plan(project, publication.revision.revision_id, native_request())
        with pytest.raises(SDKError) as denied:
            client.submit(pipeline[3][2].project_id, plan, idempotency_key="sdk-cross-scope-key")
        assert denied.value.status == 404
