"""Multiple static cases produce actual beam/shell data beyond the 200-row page."""

import json
from uuid import UUID

import pytest

from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.queries import ExportRequest, ResultQuery
from fea_backend.sdk import FEAClient
from fea_backend.solvers.registry import production_registry
from tests.contracts.test_r06_surfaces import frontend_requests, imported
from tests.evidence import completion_evidence
from tests.integration.db.r05_support import submit
from tests.integration.db.r21_support import run_worker
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_r10_mesh import worker_environment
from tests.integration.db.test_r21_exports import decoded

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


class WorkerEnvironment(dict):
    def __repr__(self):
        return "<private Worker environment>"


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-shell-3d",))


@pytest.fixture
def mixed_result(http, pipeline, registry, tmp_path, app_url, queue_engine):
    value = imported("mixed").model_dump(mode="json")
    original_case = value["load_cases"][0]
    value["load_cases"] = [
        dict(
            original_case,
            id=f"case:r21_{i:02}",
            patterns=[dict(p, factor=p["factor"] * i / 32) for p in original_case["patterns"]],
        )
        for i in range(1, 33)
    ]
    model = CanonicalModel.model_validate(value)
    prefix, revision = save(http, pipeline, model.model_dump(mode="json"))
    request = frontend_requests([model], registry, tmp_path / "request.json")[0].model_dump(
        mode="json"
    )
    request["analysis"]["case_ids"] = [case.id for case in model.load_cases]
    response = http[0].post(
        prefix + "/analysis-plans",
        headers=http[1][0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 201, response.text
    submitted, _ = submit(http, prefix, response.json()["plan"], "r21-mixed-native")
    environment = WorkerEnvironment(
        worker_environment(http[3], registry, app_url, queue_engine, engine="native-shell-3d")
    )
    worker = run_worker(environment)
    assert worker["job_id"] == submitted.json()["job_id"]
    return prefix, UUID(worker["job_id"]), environment


def test_many_case_beam_shell_exact_sdk_export_cli(http, pipeline, mixed_result, tmp_path):
    client, headers, _, _ = http
    prefix, job_id, environment = mixed_result
    token = headers[0]["Authorization"][7:]
    project = pipeline[3][0].project_id
    receipts = []
    with FEAClient("http://127.0.0.1", token, transport=client._transport) as sdk:
        overview = sdk.summary(project, job_id=job_id)
        for field in ("member_force", "shell_surface_stress"):
            query = ResultQuery(field=field, limit=200)
            expected = list(sdk.query_results(project, overview.result_id, query))
            assert len(expected) > 200, (field, len(expected))
            for format in ("csv", "json"):
                submitted = sdk.export_results(
                    project,
                    overview.result_id,
                    ExportRequest(format=format, query=query),
                    idempotency_key="r21-many-" + field + format,
                )
                outcome = run_worker(environment)
                assert outcome["job_id"] == str(submitted.job.job_id)
                status = sdk.export_status(project, submitted.job.job_id)
                assert status.job.state == "succeeded", status
                assert status.output is not None
                destination = tmp_path / (field + "." + format)
                sdk.download_artifact(project, status.output.artifact.artifact_id, destination)
                metadata, actual = decoded(destination.read_bytes(), format)
                assert actual == expected
                assert metadata["source_overview"]["provenance"] == overview.provenance.model_dump(
                    mode="json"
                )
                assert metadata["source_manifest"]["engine"] == "native-shell-3d"
                assert len(metadata["source_overview"]["summary"]["case_ids"]) == 32
                assert all(
                    a.unit == b.unit
                    and a.components == b.components
                    and a.local_axes == b.local_axes
                    and a.entity_id == b.entity_id
                    for a, b in zip(actual, expected, strict=True)
                )
                receipt = dict(
                    field=field,
                    format=format,
                    query_rows=len(expected),
                    minimum_pages=(len(expected) + 199) // 200,
                    maximum_component_error=0,
                    output=status.output.model_dump(mode="json"),
                )
                receipts.append(receipt)
                out = completion_evidence("R21")
                (out / (field + "-" + str(submitted.job.job_id) + "." + format)).write_bytes(
                    destination.read_bytes()
                )
    (completion_evidence("R21") / ("mixed-exchange-" + str(job_id) + ".json")).write_text(
        json.dumps(receipts, indent=2) + "\n", encoding="utf-8"
    )
