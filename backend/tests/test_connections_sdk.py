"""Typed source report SDK with response integrity and scope binding."""

import copy
from uuid import UUID

import httpx
import pytest

from fea_backend.domain.connections import ConnectionCheckRequest, ConnectionCheckSettings
from fea_backend.preprocessing.connections import inspect_connections
from fea_backend.sdk.client import FEAClient
from fea_backend.sdk.errors import SDKError
from scripts.connection_references import frame_truss

REVISION = UUID(int=2301)
PROJECT = UUID(int=2302)


def report():
    return inspect_connections(
        ConnectionCheckRequest.model_validate(dict(model=frame_truss(), revision_id=str(REVISION)))
    )


def test_sdk_real_typed_report_and_read_only_request():
    expected = report()
    calls = []

    def handle(request):
        calls.append(request)
        assert (
            request.method == "POST"
            and request.url.path
            == f"/api/v1/projects/{PROJECT}/revisions/{REVISION}/connection-check"
        )
        assert request.headers["Authorization"] == "Bearer synthetic-local-token"
        return httpx.Response(200, json=expected.model_dump(mode="json"))

    with FEAClient(
        "http://127.0.0.1", "synthetic-local-token", transport=httpx.MockTransport(handle)
    ) as client:
        actual = client.check_connections(PROJECT, REVISION, ConnectionCheckSettings())
    assert actual == expected and len(calls) == 1


@pytest.mark.parametrize("damage", ["revision", "report-hash", "contents", "enable-analysis"])
def test_sdk_rejects_reassigned_or_forged_report(damage):
    body = copy.deepcopy(report().model_dump(mode="json"))
    if damage == "revision":
        body["revision_id"] = str(UUID(int=9))
    elif damage == "report-hash":
        body["report_hash"] = "sha256:" + "0" * 64
    elif damage == "contents":
        body["node_connections"][0]["known_active_dofs"] = ["UX"]
    else:
        body["analysis_ready"] = True
    with FEAClient(
        "http://127.0.0.1",
        "synthetic-local-token",
        retries=0,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body)),
    ) as client:
        with pytest.raises(SDKError):
            client.check_connections(PROJECT, REVISION)
