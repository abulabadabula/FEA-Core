"""Queued/failed nonlinear results return private non-retryable conflicts over real PG."""

import json
from uuid import uuid4

import pytest

from tests.evidence import completion_evidence
from tests.integration.db.test_r16_limits import scope
from tests.integration.db.test_r18_limits import runner as material_runner
from tests.integration.db.test_r18_material_static import definition as hinge_definition
from tests.integration.db.test_r20_direct import definition as direct_definition
from tests.integration.db.test_r20_direct import direct_http as direct_http
from tests.integration.db.test_r20_direct import direct_store as direct_store
from tests.integration.db.test_r20_direct import jobs as jobs
from tests.integration.db.test_r20_direct import pipeline as pipeline
from tests.integration.db.test_r20_direct import registry as registry
from tests.numerical.native3d.test_hinge_qualification import document, settings

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("family", ["material-static", "direct-history"])
def test_queued_and_failed_result_conflicts_are_not_retryable(
    direct_http, pipeline, tmp_path, family
):
    client, headers, worker, _ = direct_http
    prefix, url = scope(direct_http, pipeline, document())
    definition = (
        hinge_definition(settings(newton=dict(max_iterations=2))).model_dump(mode="json")
        if family == "material-static"
        else direct_definition(True)
    )
    response = client.post(
        url + f"/{family}-review",
        headers=headers[0],
        json=dict(definition=definition, wall_time_seconds=60, memory_mib=512),
    )
    assert response.status_code == 200, response.text
    review = response.json()
    assert review["task"] is not None and not review["issues"], review
    response = client.post(
        url + f"/{family}-jobs",
        headers={**headers[0], "Idempotency-Key": uuid4().hex},
        json=dict(task=review["task"], expected_review_hash=review["review_hash"]),
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["job"]["job_id"]
    endpoint = prefix + f"/{family}-jobs/{job_id}"
    code = family.upper().replace("-", "_") + "_RESULT_NOT_READY"
    observations = []
    if family == "material-static":
        worker = material_runner(direct_http, tmp_path)
    for state in ["queued", "failed"]:
        if state == "failed":
            result = worker.tick()
            assert result is not None and str(result.job_id) == job_id
        response = client.get(endpoint, headers=headers[0])
        assert response.status_code == 200, response.text
        status = response.json()
        assert status["job"]["state"] == state and status["output"] is None, status
        if state == "failed":
            assert status["job"]["error_code"] == "NONLINEAR_NONCONVERGENCE"
            assert status["diagnostic"] is not None
            assert status["job"]["reserved_ms"] == 0 and status["job"]["attempt_count"] == 1
        traces = []
        for _ in range(2):
            response = (
                client.post(endpoint + "/path", headers=headers[0], json={})
                if family == "material-static"
                else client.get(endpoint + "/metadata", headers=headers[0])
            )
            assert response.status_code == 409, response.text
            error = response.json()
            assert error["code"] == code and error["retryable"] is False
            assert response.headers["Cache-Control"] == "private, no-store"
            assert "Retry-After" not in response.headers
            assert error["trace_id"] and error["trace_id"] not in traces
            traces.append(error["trace_id"])
            observations.append(dict(state=state, http_status=response.status_code, error=error))
        assert client.get(endpoint, headers=headers[0]).json() == status
    (completion_evidence("R30") / f"{family}-not-ready.json").write_text(
        json.dumps(dict(status=status, observations=observations), indent=2), encoding="utf-8"
    )
