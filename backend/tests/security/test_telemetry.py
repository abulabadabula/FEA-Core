import asyncio
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from fea_backend.api.app import create_app
from fea_backend.api.telemetry import RequestTelemetry
from fea_backend.config import Settings
from fea_backend.telemetry import CONTEXT, LOGGER, Metrics, log_context, log_event


@pytest.fixture
def events(caplog):
    old, propagate = LOGGER.level, LOGGER.propagate
    LOGGER.propagate = False
    LOGGER.setLevel(logging.INFO)
    LOGGER.addHandler(caplog.handler)
    yield caplog
    LOGGER.removeHandler(caplog.handler)
    LOGGER.setLevel(old)
    LOGGER.propagate = propagate


def records(events):
    return [json.loads(record.message) for record in events.records if record.name == LOGGER.name]


def test_log_allowlist_drops_secrets_invalid_context_and_unknown_events(events):
    identifier = uuid4().hex
    with log_context(trace_id=identifier, tenant_id="PRIVATE_TENANT", password="PRIVATE_PASSWORD"):
        log_event(
            LOGGER,
            "worker_failed",
            job_id="Bearer PRIVATE_TOKEN",
            phase=[],
            error_code="SOLVER_FAILED",
            elapsed_ms=float("nan"),
            url="?signature=PRIVATE_URL",
        )
        log_event(LOGGER, "PRIVATE_EVENT", job_id=identifier)
    assert CONTEXT.get() is None
    assert records(events) == [
        {"event": "worker_failed", "trace_id": identifier, "error_code": "SOLVER_FAILED"}
    ]
    assert "PRIVATE" not in events.text


def test_concurrent_contexts_do_not_mix(events):
    def work(_):
        trace = uuid4().hex
        with log_context(trace_id=trace):
            log_event(LOGGER, "job_submitted", job_id=trace)
        assert CONTEXT.get() is None

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(work, range(64)))
    values = records(events)
    assert len(values) == 64
    assert len({item["trace_id"] for item in values}) == 64
    assert all(item["trace_id"] == item["job_id"] for item in values)


def test_api_server_trace_errors_and_metrics_never_contain_user_data(events):
    app = create_app(Settings(database_url=None))
    assert "/api/v1/projects/{project_id}/analysis-jobs" in app.state.telemetry.operations

    @app.get("/test-only-failure")
    def fail():
        raise RuntimeError("postgresql://PRIVATE_PASSWORD Bearer PRIVATE_TOKEN")

    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.get(
            "/test-only-failure?signature=PRIVATE_SIGNATURE",
            headers={"X-Request-ID": "PRIVATE_TRACE", "Authorization": "Bearer PRIVATE_TOKEN"},
        )
        assert response.status_code == 500
        trace = response.headers["X-Request-ID"]
        assert trace != "PRIVATE_TRACE" and len(trace) == 32
        assert response.json()["trace_id"] == trace
        client.get("/unknown/PRIVATE_MODEL")
        denied = client.get("/api/v1/auth/me")
        assert denied.status_code == 401
    serialized = (
        json.dumps(records(events)) + response.text + json.dumps(app.state.telemetry.snapshot())
    )
    assert "PRIVATE" not in serialized
    value = next(item for item in records(events) if item.get("trace_id") == trace)
    assert value["error_code"] == "INTERNAL_ERROR" and value["phase"] == "http"
    assert CONTEXT.get() is None


def test_metric_series_are_bounded_and_have_no_entity_labels():
    metrics = Metrics(("/api/v1/jobs/{job_id}",))
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda i: metrics.observe(f"/private/{i}", "2xx", 25), range(2000)))
    value = metrics.snapshot()["series"]
    assert len(value) == 1 and value[0]["operation"] == "other"
    assert value[0]["count"] == 2000 and sum(value[0]["buckets"]) == 2000
    value[0]["buckets"][0] = -1
    assert metrics.snapshot()["series"][0]["buckets"][0] >= 0


def test_stream_failure_after_headers_closes_once_and_records_abort(events):
    messages = []
    metrics = Metrics(())

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"data: ok\n\n", "more_body": True})
        raise RuntimeError("PRIVATE_STREAM_SECRET")

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        messages.append(message)

    asyncio.run(RequestTelemetry(app, metrics)({"type": "http", "state": {}}, receive, send))
    assert len(messages) == 3 and messages[-1]["body"] == b""
    assert metrics.snapshot()["series"][0]["outcome"] == "aborted"
    assert "PRIVATE" not in events.text
