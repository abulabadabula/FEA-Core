"""No network: cloud envelope/queue controls and request-scoped object reuse."""

import io
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.jobs import JobOptions, QueuePolicy
from fea_backend.domain.contracts import ProjectScope
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.read_scope import artifact_read_scope
from fea_backend.infrastructure.db.paused_jobs import PausedJobRepository
from tests.contracts.test_cloud_runtime import cloud_settings
from tests.integration.artifacts.test_supabase_store import KEY, MemoryTransport, store


def test_cloud_limits_do_not_change_local_defaults():
    cloud = cloud_settings()
    assert cloud.http_body_limit_bytes == 2097152 and cloud.effective_api_max_requests == 8
    assert Settings().http_body_limit_bytes == 12582912
    assert Settings().effective_api_max_requests == 64
    with TestClient(
        create_app(cloud, identity_provider=object()), base_url="https://backend.invalid"
    ) as client:
        response = client.post("/missing", content=b"x" * 2097153)
    assert response.status_code == 413


@pytest.mark.parametrize(
    "kind",
    [
        "export",
        "spectrum",
        "spectrum_export",
        "dependency",
        "history",
        "pdelta",
        "axial",
        "material_static",
        "direct_history",
    ],
)
def test_all_cloud_task_types_rejected_before_db_access(kind):
    scope = ProjectScope(tenant_id=uuid4(), project_id=uuid4(), principal_id=uuid4())
    repository = PausedJobRepository(None, scope)
    with pytest.raises(BackendError) as error:
        repository.submit(
            None, None, "key", "hash", JobOptions(), QueuePolicy(), **{kind: object()}
        )
    assert error.value.code == "CLOUD_ANALYSIS_PAUSED"


def test_object_reuse_is_request_scoped_and_still_verifies_identity():
    transport = MemoryTransport()
    adapter = store(transport)
    expected = adapter.put_new(KEY, io.BytesIO(b"0123456789"))
    transport.requests.clear()
    with artifact_read_scope():
        assert adapter.head(KEY) == expected
        with adapter.open_range(KEY, offset=2, length=2, expected=expected) as chunks:
            assert b"".join(chunks) == b"23"
        with pytest.raises(BackendError, match="identity"):
            with adapter.open_range(
                KEY, expected=expected.model_copy(update={"checksum": "0" * 64})
            ):
                pass
    assert len(transport.requests) == 1
    with artifact_read_scope():
        assert adapter.head(KEY) == expected
    assert len(transport.requests) == 2


def test_storage_quota_denies_before_any_remote_io():
    transport = MemoryTransport()

    def denied(operation, amount):
        raise BackendError("FREE_TIER_QUOTA_EXHAUSTED", "Limit reached")

    adapter = store(transport, admit=denied)
    for action in (lambda: adapter.head(KEY), lambda: adapter.put_new(KEY, io.BytesIO(b"abc"))):
        with pytest.raises(BackendError) as error:
            action()
        assert error.value.code == "FREE_TIER_QUOTA_EXHAUSTED"
    assert transport.requests == []
