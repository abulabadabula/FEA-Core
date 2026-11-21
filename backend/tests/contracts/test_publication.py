import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from fea_backend.api.app import create_app
from fea_backend.api.body_limit import RequestBodyLimit
from fea_backend.api.models import SourceInput
from fea_backend.application.models.service import _source_projection_matches, require_etag
from fea_backend.domain.publication import ReadinessReport, RevisionMetadata
from fea_backend.errors import BackendError
from fea_backend.preprocessing.importers.frontend import parse_source_document

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "stored,incoming,expected",
    [
        ({"x": 10**160}, {"x": 1e160}, True),
        ({"x": -(10**308)}, {"x": -1e308}, True),
        ({"nodes": [{"x": 10**160, "v": True}]}, {"nodes": [{"v": True, "x": 1e160}]}, True),
        ({"x": 10**160 + 1}, {"x": 1e160}, False),
        ({"x": True}, {"x": 1}, False),
        ({"x": [1, 2]}, {"x": [2, 1]}, False),
        ({"x": "1e160"}, {"x": 1e160}, False),
        ({"x": None}, {}, False),
    ],
)
def test_source_jsonb_projection_preserves_numeric_values_and_json_types(
    stored, incoming, expected
):
    assert _source_projection_matches(stored, incoming) is expected


@pytest.mark.parametrize(
    "value", [None, "*", 'W/"draft:wrong:1"', '"old", "new"', '"branch:wrong:1"']
)
def test_strong_resource_specific_etag_preconditions(value):
    with pytest.raises(BackendError) as error:
        require_etag(value, "draft", uuid4(), 1)
    assert error.value.code == ("PRECONDITION_REQUIRED" if value is None else "PRECONDITION_FAILED")


def test_publication_cannot_claim_analysis_ready_and_schemas_match():
    with pytest.raises(ValidationError):
        ReadinessReport(
            validator_version="test",
            checked_at=datetime.now(UTC),
            content_hash=None,
            structurally_valid=True,
            deep_validation="checked",
            analysis_ready=True,
            issues=(),
        )
    for contract in (ReadinessReport, RevisionMetadata):
        assert (
            json.loads(
                (ROOT / "contracts" / (contract.__name__ + ".schema.json")).read_text("utf-8")
            )
            == contract.model_json_schema()
        )


@pytest.mark.parametrize(
    "source, code",
    [
        (b'{"a":1,"a":2}', "DUPLICATE_JSON_KEY"),
        (b'{"a":NaN}', "NONFINITE_VALUE"),
        (b"[]", "SOURCE_SCHEMA_INVALID"),
        (b"\xff", "SOURCE_JSON_INVALID"),
        ("{}".encode("utf-16"), "SOURCE_JSON_INVALID"),
    ],
)
def test_drafts_use_strict_utf8_object_source(source, code):
    with pytest.raises(BackendError) as error:
        parse_source_document(source)
    assert error.value.code == code


def test_source_size_boundary_and_identity_fields_rejected():
    with pytest.raises(BackendError) as error:
        parse_source_document(b'{"large": "123"}', max_bytes=5)
    assert error.value.code == "INPUT_TOO_LARGE"
    with pytest.raises(ValidationError):
        SourceInput(
            source_profile="canonical-si/1",
            source_document="{}",
            base_revision_id=None,
            principal_id=str(uuid4()),
        )


def test_generated_routes_are_authenticated_and_no_analysis_job_exists():
    schema = create_app().openapi()
    for path, methods in schema["paths"].items():
        if "/health/" not in path:
            for operation in methods.values():
                assert operation["security"] == [{"HTTPBearer": []}]
    assert "/api/v1/analysis-jobs" not in schema["paths"]
    assert "If-Match" in str(
        schema["paths"]["/api/v1/projects/{project_id}/branches/{branch_id}/revisions"]
    )
    with TestClient(create_app(), base_url="http://127.0.0.1") as http:
        assert http.get("/api/v1/projects", params={"tenant_id": str(uuid4())}).status_code == 401


def test_chunked_body_limit_rejects_before_json_or_service():
    output = []
    incoming = iter(
        [
            {"type": "http.request", "body": b"12345", "more_body": True},
            {"type": "http.request", "body": b"67890", "more_body": False},
        ]
    )

    async def receive():
        return next(incoming)

    async def send(message):
        output.append(message)

    async def forbidden_app(scope, receive, send):
        pytest.fail("Oversized body reached the application")

    asyncio.run(
        RequestBodyLimit(forbidden_app, max_bytes=8)(
            {"type": "http", "method": "POST"}, receive, send
        )
    )
    assert output[0]["status"] == 413
    assert json.loads(output[1]["body"])["code"] == "INPUT_TOO_LARGE"
