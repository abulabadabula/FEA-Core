"""Explicit frozen sparse method through real PG and isolated native Worker."""

import json

import pytest

from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from tests.contracts.test_modal_pipeline import modal_request
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_r11_modal import assert_absent
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]
SPARSE = "reciprocal_sparse_coordinate/1"


@pytest.mark.parametrize("kind", ["success", "mechanism"])
def test_sparse_method_frozen_and_executed_in_real_worker(http, pipeline, admin_engine, kind):
    client, headers, worker, app = http
    document = benchmark_model()
    if kind == "mechanism":
        document["elements"][0]["releases_i"] = ["RZ"]
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(document).model_dump(mode="json")
    )
    request = modal_request().model_dump(mode="json")
    request["settings"]["modal"]["settings"]["method"] = SPARSE
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    frozen = plan["execution"]["modal"]
    assert frozen["analysis"]["settings"]["method"] == SPARSE
    created = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "r13-sparse-" + kind},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert created.status_code == 202, created.text
    job = created.json()
    result = worker.tick()
    state = client.get(prefix + f"/analysis-jobs/{job['job_id']}", headers=headers[0]).json()
    if kind == "mechanism":
        assert not isinstance(result, PublishedModalResult), result
        assert_absent(admin_engine, job["job_id"])
        assert state["state"] == "failed", state
        assert state["error_code"] in ("SPARSE_ADMISSION_INVALID", "SPARSE_ADMISSION_UNRESOLVED")
        evidence = dict(state=state["state"], error_code=state["error_code"], published=False)
    else:
        assert isinstance(result, PublishedModalResult), result
        assert result.measurements.isolation == "windows-job-object/1"
        assert result.measurements.pid > 0
        assert result.header.normalization.summary.settings.method == SPARSE
        assert result.header.normalization.quality.status == "passed"
        response = client.get(
            prefix + f"/analysis-jobs/{job['job_id']}/modal-result", headers=headers[0]
        )
        assert response.status_code == 200, response.text
        assert response.headers["Cache-Control"] == "private, no-store"
        assert response.json()["provenance"]["summary"]["settings"]["method"] == SPARSE
        modes = result.header.normalization.summary.modes
        assert len(modes) == 3
        evidence = dict(
            method=SPARSE,
            state=state["state"],
            quality="passed",
            frequencies=[m.frequency_hz for m in modes],
            measurements=result.measurements.model_dump(mode="json"),
            input_hash=result.header.normalization.quality.input_hash,
            frozen_dependency=frozen["modal_dependency_hash"],
            engineering_scale_qualified=False,
        )
    (completion_evidence("R13") / f"worker-{kind}.json").write_text(
        json.dumps(evidence, indent=2),
        encoding="utf-8",
    )
