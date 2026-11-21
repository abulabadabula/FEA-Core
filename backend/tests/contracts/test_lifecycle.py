import json
import os
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from fea_backend.cli import main
from fea_backend.domain.jobs import QueuePolicy
from fea_backend.domain.lifecycle import BackupManifest, BackupObject, BackupReferences
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.infrastructure.backup.common import local_url, new_private_directory, pg_tool
from fea_backend.infrastructure.backup.snapshot import inspect_backup


@pytest.mark.parametrize(
    "key", ["../outside.bin", "/tmp/file", r"C:\outside.bin", "x/y/z/file.bin"]
)
def test_backup_keys_cannot_escape_private_root(key):
    with pytest.raises(ValidationError):
        BackupObject(key=key, checksum="sha256:" + "0" * 64, byte_length=1)


@pytest.mark.parametrize(
    "url",
    [
        "sqlite:///x",
        "postgresql://operator:PRIVATE@remote/fea",
        "postgresql://127.0.0.1",
        "postgresql://127.0.0.1/host=remote",
        "postgresql://127.0.0.1/fea?host=remote",
    ],
)
def test_maintenance_targets_must_be_explicit_local_postgres(url):
    with pytest.raises(BackendError):
        local_url(url)


def test_existing_destination_and_incomplete_backup_are_preserved(tmp_path):
    (tmp_path / "keep").write_text("original")
    with pytest.raises(BackendError):
        new_private_directory(tmp_path)
    (tmp_path / "incomplete.json").write_text("{}")
    with pytest.raises(BackendError) as error:
        inspect_backup(tmp_path)
    assert error.value.code == "BACKUP_INCOMPLETE" and (tmp_path / "keep").read_text() == "original"


def test_restored_namespace_is_stable_and_hardlinks_are_rejected(tmp_path):
    original = LocalArtifactStore(tmp_path / "original")
    restored = LocalArtifactStore(tmp_path / "restored")
    marker = restored.root / ".store-id"
    marker.write_text(original.store_id)
    assert restored.store_id == original.store_id
    os.link(marker, tmp_path / "alias")
    with pytest.raises(BackendError) as error:
        _ = restored.store_id
    assert error.value.code == "ARTIFACT_PATH_UNSAFE"


@pytest.mark.parametrize("value", [b"private:bogus", b"\xff", b" " * 200])
def test_invalid_restore_namespace_fails_closed(tmp_path, value):
    store = LocalArtifactStore(tmp_path / "objects")
    (store.root / ".store-id").write_bytes(value)
    with pytest.raises(BackendError) as error:
        _ = store.store_id
    assert error.value.code == "ARTIFACT_NAMESPACE_INVALID"


def test_backup_cli_requires_private_operator_environment(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("FEA_MAINTENANCE_DATABASE_URL", raising=False)
    assert main(["backup", "--destination", str(tmp_path / "backup")]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "MAINTENANCE_OPERATOR_REQUIRED"
    monkeypatch.setenv(
        "FEA_MAINTENANCE_DATABASE_URL", "postgresql://operator:PRIVATE_PASSWORD@remote/fea"
    )
    assert main(["backup", "--destination", str(tmp_path / "backup")]) == 2
    assert "PRIVATE" not in capsys.readouterr().out
    assert not (tmp_path / "backup").exists()


def test_operator_export_stream_is_actually_bounded(tmp_path):
    # A real Python child tests only the subprocess byte limiter, not PostgreSQL capability.
    output = tmp_path / "bounded.dump"
    with pytest.raises(BackendError) as failure:
        pg_tool(
            "python",
            ["-I", "-c", "import sys; sys.stdout.buffer.write(b'x'*256)"],
            "postgresql://operator:PRIVATE@127.0.0.1/fea",
            Path(sys.executable).parent,
            output=output,
            maximum=64,
        )
    assert failure.value.code == "BACKUP_TOO_LARGE" and output.stat().st_size <= 64
    small = tmp_path / "small.dump"
    pg_tool(
        "python",
        ["-I", "-c", "import sys; sys.stdout.buffer.write(b'valid')"],
        "postgresql://operator:PRIVATE@127.0.0.1/fea",
        Path(sys.executable).parent,
        output=small,
        maximum=64,
    )
    assert small.read_bytes() == b"valid"


def test_current_backup_requires_inventory_and_historical_manifest_remains_readable():
    from datetime import UTC, datetime

    values = dict(
        created_at=datetime.now(UTC),
        snapshot_at=datetime.now(UTC),
        app_version="0.1.0",
        store_id="local:sha256:" + "0" * 64,
        dump_checksum="sha256:" + "1" * 64,
        dump_bytes=1,
        objects=(),
        engines=("native-2d",),
        queue_policy=QueuePolicy(),
        artifact_max_bytes=1024,
        wall_seconds=120,
        memory_mib=512,
        max_dofs=1000,
    )
    with pytest.raises(ValidationError, match="reference inventory"):
        BackupManifest(**values)
    old = BackupManifest(**values, schema_version="fea-local-backup/1")
    assert old.references is None
    references = BackupReferences(
        revisions=0,
        plans=0,
        jobs=0,
        results=0,
        indexed_results=0,
        mesh_plans=0,
        export_jobs=0,
        export_outputs=0,
        checksum="sha256:" + "2" * 64,
    )
    current = BackupManifest(**values, references=references)
    assert BackupManifest.model_validate_json(current.model_dump_json()) == current


@pytest.mark.parametrize("command", ["backup", "gc"])
def test_explicit_missing_maintenance_config_fails_before_database_io(
    command, tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("FEA_MAINTENANCE_DATABASE_URL", "postgresql://127.0.0.1/unused")
    args = [command, "--env-file", str(tmp_path / "missing.env")]
    if command == "backup":
        args += ["--destination", str(tmp_path / "backup")]
    else:
        args += ["--tenant-id", "0" * 32, "--project-id", "0" * 32]
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "CONFIG_ENV_FILE_INVALID"
    assert not (tmp_path / "backup").exists()
