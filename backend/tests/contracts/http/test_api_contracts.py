import asyncio
import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.requests import ClientDisconnect

from fea_backend.api.app import create_app
from fea_backend.api.artifacts import parse_range
from fea_backend.api.error_mapping import ErrorIssue, ErrorResponse
from fea_backend.api.jobs import EventPage, JobLinks, JobResponse
from fea_backend.api.limits import LimitedStream, RequestAdmission, StreamGate
from fea_backend.application.cursors import decode_cursor, encode_cursor
from fea_backend.application.result_queries.service import bounded_lines
from fea_backend.domain.queries import (
    CreatePlanRequest,
    ExportRequest,
    FrozenPlan,
    JobPage,
    ResultOverview,
    ResultProvenance,
    ResultQuery,
    ResultSlice,
    SubmitJobRequest,
)
from fea_backend.errors import BackendError


@pytest.mark.parametrize(
    "value",
    [
        {"field": "SQL:select *"},
        {"field": "nodal_translation", "limit": True},
        {"field": "nodal_translation", "limit": 1001},
        {"field": "nodal_translation", "station_min": 0.0},
        {"field": "member_force", "station_min": 2.0, "station_max": 1.0},
        {"field": "member_force", "station_max": float("nan")},
        {"field": "nodal_translation", "components": ["UY", "UY"]},
        {"field": "nodal_translation", "expression": "eval(...)"},
    ],
)
def test_result_queries_reject_unbounded_or_ambiguous_inputs(value):
    with pytest.raises(ValidationError):
        ResultQuery.model_validate(value)


@pytest.mark.parametrize(
    "header,expected",
    [
        (None, (0, 10, 200)),
        ("bytes=2-4", (2, 3, 206)),
        ("bytes=2-", (2, 8, 206)),
        ("bytes=-3", (7, 3, 206)),
        ("bytes=-999", (0, 10, 206)),
        ("bytes=0-999", (0, 10, 206)),
    ],
)
def test_single_byte_ranges(header, expected):
    assert parse_range(header, 10) == expected


@pytest.mark.parametrize(
    "header",
    ["bytes=10-", "bytes=4-2", "bytes=-0", "bytes=-", "bytes=1-2,4-5", "items=1-2", "bytes=a-b"],
)
def test_invalid_ranges_are_explicit(header):
    with pytest.raises(BackendError) as caught:
        parse_range(header, 10)
    assert caught.value.code == "RANGE_NOT_SATISFIABLE"


def test_empty_file_is_valid_without_range():
    assert parse_range(None, 0) == (0, 0, 200)
    with pytest.raises(BackendError):
        parse_range("bytes=0-", 0)


def test_cursor_is_bound_and_size_limited():
    value = encode_cursor("scope:result:query", "120")
    assert decode_cursor(value, "scope:result:query") == "120"
    for bad, binding in (
        (value, "other-scope"),
        ("!bad", "scope:result:query"),
        ("x" * 2049, "scope:result:query"),
    ):
        with pytest.raises(BackendError) as caught:
            decode_cursor(bad, binding)
        assert caught.value.code == "CURSOR_INVALID"


def test_stream_admission_has_global_and_identity_limits():
    gate, owner, other = StreamGate(2, 1), uuid4(), uuid4()
    first = gate.acquire(owner)
    with pytest.raises(BackendError):
        gate.acquire(owner)
    second = gate.acquire(other)
    with pytest.raises(BackendError):
        gate.acquire(uuid4())
    first.release()
    first.release()
    assert gate.active == 1
    second.release()
    assert gate.active == 0 and gate.owners == {}


def test_actual_response_send_failure_closes_resource_and_releases_slot():
    gate = StreamGate(1, 1)
    closed = []

    async def stream():
        yield b"some bytes"

    response = LimitedStream(stream())
    response.slot = gate.acquire(uuid4())
    response.close_callback = lambda: closed.append(True)

    async def send(message):
        if message["type"] == "http.response.body":
            raise OSError("Injected disconnected socket")

    async def receive():
        return {"type": "http.request"}

    async def run():
        with pytest.raises(ClientDisconnect):
            await response({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send)

    asyncio.run(run())
    assert closed == [True] and gate.active == 0


def test_request_admission_rejects_overlap_and_recovers():
    async def run():
        entered, release = asyncio.Event(), asyncio.Event()

        async def inner(scope, receive, send):
            entered.set()
            await release.wait()

        admission = RequestAdmission(inner, 1)
        output = []

        async def send(message):
            output.append(message)

        async def receive():
            return {"type": "http.request"}

        first = asyncio.create_task(admission({"type": "http"}, receive, send))
        await entered.wait()
        await admission({"type": "http"}, receive, send)
        assert next(m for m in output if m["type"] == "http.response.start")["status"] == 429
        release.set()
        await first
        assert admission.active == 0

    asyncio.run(run())


def test_json_line_decoder_spans_chunks_and_refuses_unterminated_rows():
    assert list(bounded_lines(iter([b'{"a":', b'1}\n{"b":2}\n']))) == [b'{"a":1}\n', b'{"b":2}\n']
    for chunks in ([b"x" * 65537], [b"{}"]):
        with pytest.raises(BackendError):
            list(bounded_lines(iter(chunks)))


def test_http_error_contracts_do_not_echo_inputs():
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.get("/api/v1/projects/not-a-uuid/analysis-jobs")
        assert response.status_code == 401 and response.json()["code"] == "AUTH_INVALID"
        assert response.json()["trace_id"] == response.headers["X-Request-ID"]
        for body in ('{"x":1,"x":2}', '{"value":NaN}', '{"secret":"TEST_ONLY_PRIVATE"'):
            response = client.post(
                "/api/v1/projects", content=body, headers={"Content-Type": "application/json"}
            )
            assert response.status_code == 400
            assert "TEST_ONLY_PRIVATE" not in response.text and "detail" not in response.json()
            assert response.json()["trace_id"] == response.headers["X-Request-ID"]
        for key in ("token", "%74oken", "access_token", "api_key"):
            assert (
                client.get("/api/v1/health/live?" + key + "=TEST_ONLY_PRIVATE").status_code == 403
            )


def test_actual_openapi_and_exported_query_schemas():
    root = Path(__file__).resolve().parents[3] / "contracts"
    for contract in (
        ErrorIssue,
        ErrorResponse,
        EventPage,
        JobLinks,
        JobResponse,
        CreatePlanRequest,
        ExportRequest,
        FrozenPlan,
        JobPage,
        ResultOverview,
        ResultProvenance,
        ResultQuery,
        ResultSlice,
        SubmitJobRequest,
    ):
        assert (
            json.loads((root / (contract.__name__ + ".schema.json")).read_text("utf-8"))
            == contract.model_json_schema()
        )
    schema = create_app().openapi()
    assert schema == json.loads((root / "openapi.json").read_text("utf-8"))
    paths = schema["paths"]
    prefix = "/api/v1/projects/{project_id}"
    assert "202" in paths[prefix + "/analysis-jobs"]["post"]["responses"]
    stream = paths[prefix + "/analysis-jobs/{job_id}/events"]["get"]
    assert set(stream["responses"]["200"]["content"]) == {"text/event-stream"}
    assert "Last-Event-ID" in {p["name"] for p in stream["parameters"]}
    binary = paths[prefix + "/artifacts/{artifact_id}/download"]["get"]
    assert set(binary["responses"]["200"]["content"]) == {"application/octet-stream"}
    operations = [
        v["operationId"] for p in paths.values() for v in p.values() if "operationId" in v
    ]
    assert len(operations) == len(set(operations))
