"""Local-only proof that metered entry points fail before provider/DB calls."""

import asyncio
from uuid import uuid4

import pytest

from fea_backend.config import Settings
from fea_backend.errors import BackendError
from fea_backend.workers.cloud.dispatch import compensate, publish
from fea_backend.workers.cloud.health import snapshot_available
from fea_backend.workers.cloud.messages import Notification
from fea_backend.workers.cloud.runtime import parent_worker
from fea_backend.workers.cloud.sandbox import SandboxExecutor


def test_cloud_flag_cannot_override_repository_policy():
    with pytest.raises(ValueError, match="CONFIG_CLOUD_COST_LOCK"):
        Settings(cloud_analysis_enabled=True)


def test_aws_default_and_external_s3_are_disabled_but_loopback_is_allowed():
    for endpoint in (None, "https://s3.amazonaws.com", "https://paid-storage.invalid"):
        with pytest.raises(ValueError, match="CONFIG_PAID_STORAGE_DISABLED"):
            Settings(
                artifact_backend="s3",
                artifact_s3_bucket="test",
                artifact_s3_region="test",
                artifact_s3_endpoint=endpoint,
            )
    assert (
        Settings(
            artifact_backend="s3",
            artifact_s3_bucket="test",
            artifact_s3_region="test",
            artifact_s3_endpoint="http://127.0.0.1:9000",
        ).artifact_backend
        == "s3"
    )


@pytest.mark.parametrize("entry", ["publish", "compensate", "worker", "sandbox", "snapshot"])
def test_metered_entry_points_refuse_before_any_external_operation(entry, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("A local policy test must never access a provider or database")

    monkeypatch.setattr("fea_backend.workers.cloud.dispatch.make_engine", forbidden)
    monkeypatch.setattr("fea_backend.workers.cloud.runtime.make_engine", forbidden)
    with pytest.raises(BackendError) as caught:
        if entry == "publish":
            asyncio.run(publish(Notification(job_id=uuid4(), generation=1), "local-policy-only"))
        elif entry == "compensate":
            compensate(object())
        elif entry == "worker":
            with parent_worker(object()):
                pytest.fail("Worker started")
        elif entry == "sandbox":
            asyncio.run(
                SandboxExecutor("snap_localonly")._run(
                    None, b"", tmp_path, lambda: False, lambda _: None
                )
            )
        else:
            asyncio.run(snapshot_available("snap_localonly"))
    assert caught.value.code == "CLOUD_ANALYSIS_PAUSED"
    assert not list(tmp_path.iterdir())
