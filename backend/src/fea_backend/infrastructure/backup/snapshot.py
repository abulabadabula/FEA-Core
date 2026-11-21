"""Coordinated local snapshots: one exported DB snapshot plus immutable verified blobs."""

from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from sqlalchemy import Engine, text

from fea_backend import __version__
from fea_backend.config import Settings
from fea_backend.domain.lifecycle import BackupManifest, BackupObject
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.infrastructure.backup.common import (
    HEAD,
    audit,
    checksum,
    maintenance,
    new_private_directory,
    pg_tool,
)
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.identity.admin import write_private_file


def backup(
    engine: Engine, url: str, settings: Settings, destination: Path, binary_dir: Path | None = None
) -> dict[str, object]:
    if settings.profile != "local" or settings.artifact_backend != "local":
        raise BackendError("BACKUP_BACKEND_UNSUPPORTED", "Only verified local backup is available")
    started = perf_counter()
    store = LocalArtifactStore(
        settings.data_dir / "artifacts", max_bytes=settings.artifact_max_bytes
    )
    if destination.absolute().resolve().is_relative_to(settings.data_dir.absolute().resolve()):
        raise BackendError("BACKUP_PATH_UNSAFE", "Backup must be outside the live data root")
    with maintenance(
        engine, allowed_revisions=("0010_lifecycle", "0011_model_proposals", HEAD)
    ) as conn:
        snapshot_at = conn.scalar(text("SELECT clock_timestamp()"))
        schema = conn.scalar(text("SELECT version_num FROM fea.alembic_version"))
        references = (
            inventory(conn, store.store_id, code="BACKUP_REFERENCE_INVALID")
            if schema == HEAD
            else None
        )
        rows = (
            conn.execute(
                text("""SELECT storage_key,store_id,checksum,byte_length,state
            FROM fea.artifacts WHERE state IN ('staged','published','corrupt') ORDER BY storage_key
            LIMIT 10001""")
            )
            .mappings()
            .all()
        )
        if len(rows) > 10000:
            raise BackendError(
                "BACKUP_TOO_LARGE", "Use an independently reviewed larger-data backup procedure"
            )
        object_bytes = sum(int(row["byte_length"]) for row in rows)
        if object_bytes >= 17179869184:
            raise BackendError("BACKUP_TOO_LARGE", "Artifacts exceed the local backup budget")
        if any(row["store_id"] != store.store_id for row in rows):
            raise BackendError(
                "BACKUP_STORE_MISMATCH", "Every retained artifact must use this local store"
            )
        target = new_private_directory(destination)
        write_private_file(target / "incomplete.json", '{"operation":"backup"}\n')
        blobs = LocalArtifactStore(target / "objects", max_bytes=settings.artifact_max_bytes)
        objects = []
        for row in rows:
            actual = store.head(row["storage_key"])
            if (actual.checksum, actual.byte_length) != (row["checksum"], row["byte_length"]):
                raise BackendError("ARTIFACT_CORRUPT", "Retained content differs from metadata")
            with store._open(store._path(row["storage_key"])) as source:
                copied = blobs.put_new(row["storage_key"], source)
            if copied != actual:
                raise BackendError("ARTIFACT_CORRUPT", "Backup copy changed")
            objects.append(
                BackupObject(
                    key=row["storage_key"], checksum=actual.checksum, byte_length=actual.byte_length
                )
            )
        snapshot = conn.scalar(text("SELECT pg_export_snapshot()"))
        pg_tool(
            "pg_dump",
            [
                "--format=custom",
                "--schema=fea",
                "--no-owner",
                "--no-acl",
                "--snapshot=" + str(snapshot),
            ],
            url,
            binary_dir,
            output=target / "database.dump",
            maximum=17179869184 - object_bytes,
        )
        dump_hash, dump_size = checksum(target / "database.dump")
        manifest = BackupManifest(
            schema_version="fea-local-backup/2" if references is not None else "fea-local-backup/1",
            schema_revision=schema,
            created_at=datetime.now(UTC),
            snapshot_at=snapshot_at,
            app_version=__version__,
            store_id=store.store_id,
            dump_checksum=dump_hash,
            dump_bytes=dump_size,
            objects=tuple(objects),
            engines=settings.solver_allowlist,
            queue_policy=settings.queue_policy,
            artifact_max_bytes=settings.artifact_max_bytes,
            wall_seconds=settings.analysis_wall_time_seconds,
            memory_mib=settings.analysis_memory_mib,
            max_dofs=settings.analysis_max_dofs,
            references=references,
        )
        audit(conn, "backup", dict(objects=len(objects), dump_checksum=dump_hash))
        write_private_file(
            target / "manifest.json", manifest.model_dump_json(indent=2, exclude_none=True) + "\n"
        )
    (target / "incomplete.json").unlink()
    return dict(
        status="backed_up",
        objects=len(objects),
        elapsed_seconds=perf_counter() - started,
        manifest_checksum=checksum(target / "manifest.json")[0],
        references=references.model_dump(mode="json") if references is not None else None,
    )


def inspect_backup(directory: Path) -> BackupManifest:
    directory = directory.absolute()
    LocalArtifactStore._safe(directory)
    if (directory / "incomplete.json").exists():
        raise BackendError("BACKUP_INCOMPLETE", "Incomplete backups cannot be restored")
    if not (directory / "objects").is_dir():
        raise BackendError("BACKUP_INCOMPLETE", "Backup object directory missing")
    checksum(directory / "manifest.json", 16777216)
    try:
        value = BackupManifest.model_validate_json((directory / "manifest.json").read_bytes())
    except ValueError:
        raise BackendError("BACKUP_MANIFEST_INVALID", "Invalid private backup manifest") from None
    if checksum(directory / "database.dump") != (value.dump_checksum, value.dump_bytes):
        raise BackendError("BACKUP_CHECKSUM_INVALID", "Database dump checksum differs")
    store = LocalArtifactStore(directory / "objects", max_bytes=value.artifact_max_bytes)
    for item in value.objects:
        actual = store.head(item.key)
        if (actual.checksum, actual.byte_length) != (item.checksum, item.byte_length):
            raise BackendError("BACKUP_CHECKSUM_INVALID", "Backup object checksum differs")
    return value
