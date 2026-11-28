import asyncio
import hashlib
import json
from types import SimpleNamespace

import pytest

from fea_backend.domain.execution import ProcessMeasurements
from fea_backend.errors import BackendError
from fea_backend.workers.cloud.sandbox import SandboxExecutor, bounded_context, download


@pytest.fixture(scope="module")
def context():
    from tests.contracts.test_free_spatial import static_context

    return static_context()


class Stream:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def read(self, maximum):
        return self.value[:maximum]


class Filesystem:
    def __init__(self, receipt, data=b"verified-output"):
        self.receipt = receipt
        self.data = data
        self.entries = [SimpleNamespace(path="raw.json", kind="file")]

    def open(self, name, mode):
        assert mode == "rb"
        value = json.dumps(self.receipt).encode() if name.endswith("receipt.json") else self.data
        return Stream(value)

    async def listdir(self, path):
        return self.entries


@pytest.fixture
def remote():
    data = b"verified-output"
    measurements = ProcessMeasurements(
        isolation="vercel-sandbox-linux/1",
        pid=100,
        exit_code=0,
        elapsed_ms=100,
        cpu_ms=50,
        peak_memory_bytes=1024,
        log_bytes=0,
        output_bytes=len(data),
        error_code=None,
    )
    return SimpleNamespace(
        fs=Filesystem(
            {
                "measurements": measurements.model_dump(),
                "files": [
                    {
                        "name": "raw.json",
                        "size": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                ],
            }
        )
    )


def test_verified_download(context, remote, tmp_path):
    measured = asyncio.run(download(remote, context, tmp_path))
    assert measured.isolation == "vercel-sandbox-linux/1"
    assert (tmp_path / "raw.json").read_bytes() == b"verified-output"
    assert [(row.name, row.bytes_read) for row in measured.output_transfers] == [
        ("receipt.json", len(json.dumps(remote.fs.receipt).encode())),
        ("raw.json", len(b"verified-output")),
    ]
    assert all(row.elapsed_ms >= 0 for row in measured.output_transfers)
    assert measured.timings_ms["output_listing"] >= 0


@pytest.mark.parametrize("data", [b"tampered-output", b"short", b"verified-output-extra"])
def test_download_rejects_corruption_truncation_and_extra_bytes(context, remote, tmp_path, data):
    remote.fs.data = data
    with pytest.raises(BackendError) as caught:
        asyncio.run(download(remote, context, tmp_path))
    assert caught.value.code in {"OUTPUT_LIMIT", "RESULT_INTEGRITY_INVALID"}
    assert not (tmp_path / "raw.json").exists()


@pytest.mark.parametrize("kind", ["symlink", "directory", "other"])
def test_download_rejects_non_regular_files(context, remote, tmp_path, kind):
    remote.fs.entries[0].kind = kind
    with pytest.raises(BackendError, match="listing"):
        asyncio.run(download(remote, context, tmp_path))


@pytest.mark.parametrize(
    "mutation", ["escape", "duplicate", "wrong-total", "wrong-isolation", "extra"]
)
def test_download_rejects_untrusted_receipts(context, remote, tmp_path, mutation):
    receipt = remote.fs.receipt
    if mutation == "escape":
        receipt["files"][0]["name"] = "../raw.json"
    elif mutation == "duplicate":
        receipt["files"].append(receipt["files"][0])
    elif mutation == "wrong-total":
        receipt["measurements"]["output_bytes"] += 1
    elif mutation == "wrong-isolation":
        receipt["measurements"]["isolation"] = "windows-job-object/1"
    else:
        remote.fs.entries.append(SimpleNamespace(path="unexpected.json", kind="file"))
    with pytest.raises(BackendError) as caught:
        asyncio.run(download(remote, context, tmp_path))
    assert caught.value.code == "OUTPUT_INVALID"


@pytest.mark.parametrize(
    "code", ["WALL_TIME_LIMIT", "CPU_TIME_LIMIT", "OUT_OF_MEMORY", "OUTPUT_LIMIT"]
)
def test_remote_failure_never_downloads_output(context, remote, tmp_path, code):
    remote.fs.receipt["measurements"]["error_code"] = code
    with pytest.raises(BackendError) as caught:
        asyncio.run(download(remote, context, tmp_path))
    assert caught.value.code == code and not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "change",
    [
        {"output_bytes": 1048577},
        {"wall_seconds": 31},
        {"cpu_seconds": 31},
        {"memory_mib": 513},
        {"blas_threads": 2},
    ],
)
def test_unsupported_limits_fail_before_vm_creation(context, change):
    changed = context.model_copy(update={"limits": context.limits.model_copy(update=change)})
    with pytest.raises(BackendError) as caught:
        bounded_context(changed)
    assert caught.value.code == "CLOUD_PLAN_UNSUPPORTED"


def test_precancelled_attempt_never_creates_directory_or_vm(context, tmp_path):
    target = tmp_path / "attempt"
    with pytest.raises(BackendError) as caught:
        SandboxExecutor("snap_test")(context, target, cancel=lambda: True)
    assert caught.value.code == "CLOUD_ANALYSIS_PAUSED" and not target.exists()


@pytest.mark.parametrize("cancelled", [False, True])
def test_sdk_lifecycle_always_destroys_attempt_and_keeps_snapshot(
    context, tmp_path, monkeypatch, cancelled
):
    sdk = pytest.importorskip("vercel.sandbox")
    import fea_backend.workers.cloud.sandbox as subject

    # Local SDK fault-model test only; the SDK create call below is replaced.
    monkeypatch.setattr(subject, "require_cloud_execution", lambda *args: None)
    monkeypatch.setattr(subject, "runtime_wheel", lambda _: (b"reviewed-package", "a" * 64))

    observed = {}

    class Batch:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def write_bytes(self, name, data, mode):
            observed[name] = data

    class FS:
        async def mkdir(self, path):
            pass

        def batch(self, cwd):
            return Batch()

    class Runtime:
        fs = FS()

        async def create_command(self, command, args, **kwargs):
            observed["command"] = (command, args, kwargs)

            class Command:
                returncode = 0

                async def wait(self):
                    return 0

            return Command()

    class Box:
        async def session(self):
            return Runtime()

        async def destroy(self, **kwargs):
            observed["destroy"] = kwargs

    async def create(**kwargs):
        assert observed["reserved"] == (context.attempt_id, "snap_test")
        observed["create"] = kwargs
        return Box()

    async def downloaded(*args):
        return "measurements"

    monkeypatch.setattr(sdk, "create_sandbox", create)
    monkeypatch.setattr(subject, "download", downloaded)
    executor = SandboxExecutor(
        "snap_test", reserve=lambda attempt, snapshot: observed.update(reserved=(attempt, snapshot))
    )
    operation = executor._run(
        context, bounded_context(context), tmp_path, lambda: cancelled, lambda _: None
    )
    if cancelled:
        with pytest.raises(BackendError) as caught:
            asyncio.run(operation)
        assert caught.value.code == "CANCELLED"
    else:
        assert asyncio.run(operation) == "measurements"
        assert set(observed["create"]) == {
            "name",
            "source",
            "resources",
            "execution_time_limit",
            "persistent",
            "ports",
            "network_policy",
            "region",
        }
        assert observed["create"]["network_policy"].model_dump()["mode"] == "deny-all"
        assert observed["create"]["ports"] == []
        assert observed["create"]["name"] == "fea-core-attempt-" + context.attempt_id.hex
        assert observed["context.json"] == bounded_context(context)
        assert b"database_url" not in observed["context.json"]
        assert observed["command"][1] == ["-I", "/vercel/sandbox/job/runner.py", "a" * 64]
        assert observed["runtime.whl"] == b"reviewed-package"
    assert observed["destroy"] == {"delete_orphan_snapshots": False}


def test_denied_reservation_never_calls_sdk_and_retains_orphan_fence(
    context, tmp_path, monkeypatch
):
    sdk = pytest.importorskip("vercel.sandbox")
    from tests.contracts.test_cloud_runtime import free_compute_settings

    def denied(attempt, snapshot):
        raise BackendError("CLOUD_ALLOCATION_DENIED", "Already reserved")

    async def forbidden(**kwargs):
        raise AssertionError("No VM may be created after a rejected reservation")

    monkeypatch.setattr(sdk, "create_sandbox", forbidden)
    monkeypatch.setattr(
        "fea_backend.workers.cloud.sandbox.runtime_wheel", lambda _: (b"reviewed-package", "a" * 64)
    )
    executor = SandboxExecutor("snap_test", settings=free_compute_settings(), reserve=denied)
    with pytest.raises(BackendError) as e:
        asyncio.run(
            executor._run(
                context, bounded_context(context), tmp_path, lambda: False, lambda _: None
            )
        )
    assert e.value.code == "CLOUD_ALLOCATION_DENIED"
    assert executor.cleanup_confirmed is False
