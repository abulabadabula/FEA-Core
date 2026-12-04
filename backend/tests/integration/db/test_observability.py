"""Real HTTP trace -> durable job ID -> isolated worker attempt/result logs."""

import json
import logging
from threading import Barrier, Lock

import pytest

from fea_backend.domain.execution import PublishedResult
from fea_backend.telemetry import LOGGER
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import plan_and_submit, save
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def test_trace_joins_real_http_job_and_isolated_worker_without_secrets(
    http, pipeline, cantilever, caplog, monkeypatch
):
    monkeypatch.setattr(LOGGER, "propagate", False)
    previous_level = LOGGER.level
    LOGGER.isEnabledFor(logging.INFO)  # Exercise an existing cached decision in focused runs too.
    LOGGER.setLevel(logging.INFO)  # Clear cached isEnabledFor results from prior tests.
    LOGGER.addHandler(caplog.handler)
    try:
        cantilever["metadata"]["name"] = "PRIVATE_CLIENT_MODEL"
        prefix, revision = save(http, pipeline, cantilever)
        submitted, _ = plan_and_submit(http, prefix, revision)
        worker = http[2]
        worker.parallel_artifacts = True
        put_new = worker.artifacts.store.put_new
        first_uploads = Barrier(2, timeout=5)
        lock = Lock()
        upload_count = 0

        def upload(key, source):
            nonlocal upload_count
            with lock:
                upload_count += 1
                concurrent = upload_count <= 2
            if concurrent:
                first_uploads.wait()
            return put_new(key, source)

        monkeypatch.setattr(worker.artifacts.store, "put_new", upload)
        result = worker.tick()
        assert upload_count == 3
        assert isinstance(result, PublishedResult)
        values = [json.loads(item.message) for item in caplog.records if item.name == LOGGER.name]
        accepted = next(item for item in values if item["event"] == "job_submitted")
        completed = next(item for item in values if item["event"] == "worker_completed")
        assert accepted["trace_id"] == submitted.headers["X-Request-ID"]
        assert completed["job_id"] == accepted["job_id"] == str(result.job_id)
        assert completed["attempt_id"] == str(result.attempt_id)
        assert completed["result_id"] == str(result.result_id)
        assert completed["trace_id"] != accepted["trace_id"]
        assert completed["engine"] == "native-2d" and completed["phase"] == "publishing"
        assert completed["peak_memory_bytes"] > 0 and completed["output_bytes"] > 0
        phases = [item for item in values if item["event"] == "worker_phase"]
        assert phases and all(item["trace_id"] == completed["trace_id"] for item in phases)
        uploads = [item for item in phases if item.get("stage") == "artifact_upload"]
        assert {item["artifact_kind"] for item in uploads} == {
            "result_field", "diagnostic", "result_manifest",
        }
        assert all(item["elapsed_ms"] >= 0 for item in uploads)
        assert any(item.get("stage") == "result_publish" for item in phases)
        assert http[2].metrics.snapshot()["series"][0]["outcome"] == "success"
        assert any(
            item["operation"] == "/api/v1/projects/{project_id}/analysis-jobs"
            and item["outcome"] == "2xx"
            for item in http[3].state.telemetry.snapshot()["series"]
        )
        serialized = json.dumps(values) + json.dumps(http[3].state.telemetry.snapshot())
        assert "PRIVATE_CLIENT_MODEL" not in serialized
        for headers in http[1]:
            assert headers["Authorization"].split(" ", 1)[1] not in serialized
        assert str(pipeline[3][0].tenant_id) not in serialized
    finally:
        LOGGER.removeHandler(caplog.handler)
        LOGGER.setLevel(previous_level)
