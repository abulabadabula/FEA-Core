"""Read-only cloud probes. Health requests never create or run a Sandbox."""

import asyncio
import hashlib
import time
from datetime import timedelta

from fea_backend.config import Settings
from fea_backend.infrastructure.artifacts.factory import artifact_store
from fea_backend.workers.cloud.policy import require_cloud_execution

SENTINEL_BYTES = b"fea-core-cloud-readiness/1\n"
SENTINEL_KEY = "/".join(["0" * 32] * 3 + ["1" * 32]) + ".bin"
QUEUE_PROTOCOL = "fea-core-native-worker-v1/1"


async def snapshot_available(snapshot_id: str) -> bool:
    require_cloud_execution()
    import anyio
    from vercel import sandbox
    from vercel.api import session
    from vercel.sandbox import SandboxServiceOptions

    with anyio.fail_after(5):
        async with session(
            service_options=[SandboxServiceOptions(request_timeout=timedelta(seconds=3))]
        ):
            snapshot = await sandbox.get_snapshot(snapshot_id=snapshot_id)
            return snapshot.status == "created" and (
                snapshot.expires_at is None or snapshot.expires_at > int(time.time() * 1000) + 90000
            )


def remote_checks(settings: Settings) -> dict[str, str]:
    checks = {"storage": "unavailable", "snapshot": "unavailable"}
    try:
        descriptor = artifact_store(settings).head(SENTINEL_KEY)
        if (
            descriptor.byte_length == len(SENTINEL_BYTES)
            and descriptor.checksum == "sha256:" + hashlib.sha256(SENTINEL_BYTES).hexdigest()
        ):
            checks["storage"] = "ok"
    except Exception:
        pass
    try:
        if settings.cloud_snapshot_id and asyncio.run(
            snapshot_available(settings.cloud_snapshot_id)
        ):
            checks["snapshot"] = "ok"
    except Exception:
        pass
    return checks
