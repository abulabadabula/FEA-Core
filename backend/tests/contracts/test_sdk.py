"""Test-only HTTP transport failures/protocol limits; not numerical capability evidence."""

import hashlib
from threading import Event
from uuid import UUID

import httpx
import pytest

from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.sdk import FEAClient, SDKError


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/test",
        "http://a/?token=x",
        "https://user:secret@a",
        "https://a/api",
        "https://a/#x",
    ],
)
def test_sdk_does_not_accept_credential_or_path_base_urls(url):
    with pytest.raises(SDKError, match="SDK_BASE_URL_INVALID"):
        FEAClient(url, "TEST_ONLY")


def test_errors_do_not_echo_secrets_and_auth_is_not_retried():
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(
            401,
            json={"code": "AUTH_INVALID", "message": "TEST_ONLY_PRIVATE"},
            headers={"X-Request-ID": "test-trace"},
        )

    with FEAClient(
        "http://127.0.0.1", "TEST_ONLY_PRIVATE", transport=httpx.MockTransport(handle)
    ) as client:
        with pytest.raises(SDKError) as error:
            client.job(UUID(int=1), UUID(int=2))
        assert error.value.code == "AUTH_INVALID" and error.value.trace_id == "test-trace"
        assert "TEST_ONLY_PRIVATE" not in repr(error.value)
        assert len(calls) == 1


def test_submit_retries_only_exact_key_body_and_refreshes_header(cantilever):
    # Reject response avoids creating a test-only production plan; real plan retry is DB-tested.
    calls, tokens = [], iter(["TEST_ONLY_FIRST", "TEST_ONLY_REFRESHED"])

    def handle(request):
        calls.append((dict(request.headers), request.read()))
        if len(calls) == 1:
            raise httpx.ReadError("TEST_ONLY_PRIVATE", request=request)
        return httpx.Response(409, json={"code": "PLAN_EXPIRED"})

    with FEAClient(
        "http://127.0.0.1", lambda: next(tokens), transport=httpx.MockTransport(handle)
    ) as client:
        with pytest.raises(SDKError, match="PLAN_EXPIRED"):
            client._json(
                "POST",
                "/api/v1/projects/test/analysis-jobs",
                dict,
                body={"plan_id": "TEST_ONLY"},
                headers={"Idempotency-Key": "fixed-request-key"},
                retry=True,
            )
    assert calls[0][1] == calls[1][1]
    assert [c[0]["idempotency-key"] for c in calls] == ["fixed-request-key"] * 2
    assert calls[1][0]["authorization"] == "Bearer TEST_ONLY_REFRESHED"


def test_non_idempotent_writes_are_not_automatically_repeated():
    calls = []

    def handle(request):
        calls.append(request)
        raise httpx.ReadError("TEST_ONLY_PRIVATE", request=request)

    with FEAClient(
        "http://127.0.0.1", "TEST_ONLY", transport=httpx.MockTransport(handle)
    ) as client:
        with pytest.raises(SDKError, match="SDK_TRANSPORT_ERROR"):
            client.create_model(UUID(int=1), "test", 2)
    assert len(calls) == 1


def test_wait_cancellation_occurs_before_network_access():
    cancelled = Event()
    cancelled.set()

    def handle(request):
        pytest.fail("Cancelled SDK wait must not access the network")

    with FEAClient(
        "http://127.0.0.1", "TEST_ONLY", transport=httpx.MockTransport(handle)
    ) as client:
        with pytest.raises(SDKError, match="SDK_WAIT_CANCELLED"):
            client.wait(UUID(int=1), UUID(int=2), cancel_event=cancelled)


def test_invalid_error_and_schema_payloads_are_sanitized():
    replies = iter(
        [
            httpx.Response(503, json={"code": "TEST_ONLY secret input"}),
            httpx.Response(200, json={"secret": "TEST_ONLY"}),
        ]
    )
    with FEAClient(
        "http://127.0.0.1",
        "TEST_ONLY",
        retries=0,
        transport=httpx.MockTransport(lambda _: next(replies)),
    ) as client:
        with pytest.raises(SDKError, match="SDK_HTTP_ERROR"):
            client.job(UUID(int=1), UUID(int=2))
        with pytest.raises(SDKError, match="SDK_PROTOCOL_ERROR"):
            client.job(UUID(int=1), UUID(int=2))


def test_corrupt_download_never_replaces_destination_or_leaves_partial_file(tmp_path):
    data = b"expected test-only object"
    descriptor = ArtifactDescriptor(
        artifact_id=UUID(int=3),
        tenant_id=UUID(int=1),
        project_id=UUID(int=2),
        model_id=None,
        revision_id=None,
        job_id=None,
        attempt_id=None,
        created_by=UUID(int=4),
        kind="diagnostic",
        format="bin",
        media_type="application/octet-stream",
        state="published",
        byte_length=len(data),
        checksum="sha256:" + hashlib.sha256(data).hexdigest(),
        created_at="2026-10-23T00:00:00Z",
    )

    def handle(request):
        return (
            httpx.Response(200, content=b"corrupt")
            if request.url.path.endswith("/download")
            else httpx.Response(200, json=descriptor.model_dump(mode="json"))
        )

    with FEAClient(
        "http://127.0.0.1", "TEST_ONLY", transport=httpx.MockTransport(handle)
    ) as client:
        destination = tmp_path / "result.bin"
        with pytest.raises(SDKError, match="SDK_DOWNLOAD_INCOMPLETE"):
            client.download_artifact(UUID(int=2), UUID(int=3), destination)
        assert not destination.exists() and list(tmp_path.iterdir()) == []
