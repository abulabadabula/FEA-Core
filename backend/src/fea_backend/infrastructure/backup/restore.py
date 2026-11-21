"""Restore a trusted operator backup into a new empty isolated local installation."""

import json
from pathlib import Path
from time import perf_counter
from uuid import UUID

from sqlalchemy import text

from fea_backend.application.analysis_plans.planner import plan_hash
from fea_backend.config import Settings
from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.execution import parse_published_result
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.infrastructure.backup.common import (
    HEAD,
    audit,
    local_url,
    new_private_directory,
    pg_tool,
)
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.backup.snapshot import inspect_backup
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.migrate import upgrade_connection
from fea_backend.infrastructure.identity.admin import (
    IdentityAdministrator,
    write_credential_file,
    write_private_file,
)
from fea_backend.infrastructure.identity.provisioning import provision_roles, write_runtime_config
from fea_backend.solvers.registry import production_registry


def restore(
    url: str,
    backup_directory: Path,
    destination: Path,
    credential_id: UUID,
    binary_dir: Path | None = None,
    *,
    port: int = 8000,
) -> dict[str, object]:
    parsed = local_url(url)
    if destination.absolute().resolve().is_relative_to(backup_directory.absolute().resolve()):
        raise BackendError("BACKUP_PATH_UNSAFE", "Restore outside the retained backup directory")
    manifest = inspect_backup(backup_directory)
    if len(production_registry(manifest.engines).available()) != len(set(manifest.engines)):
        raise BackendError(
            "RESTORE_ENGINE_UNAVAILABLE", "Install the backed-up verified engines first"
        )
    settings = Settings(
        port=port,
        data_dir=destination.absolute() / "data",
        solver_allowlist=manifest.engines,
        queue_policy=manifest.queue_policy,
        artifact_max_bytes=manifest.artifact_max_bytes,
        analysis_wall_time_seconds=manifest.wall_seconds,
        analysis_memory_mib=manifest.memory_mib,
        analysis_max_dofs=manifest.max_dofs,
    )
    started = perf_counter()
    engine = make_engine(url, pool_size=1, max_overflow=0)
    target = None
    try:
        # Same key as init; held at session level across pg_restore's separate connection.
        with engine.connect() as guard:
            if not guard.scalar(
                text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user")
            ):
                raise BackendError(
                    "MAINTENANCE_OPERATOR_REQUIRED", "Separate privileged operator required"
                )
            if not guard.scalar(text("SELECT pg_try_advisory_lock(4218917001)")):
                raise BackendError("MAINTENANCE_BUSY", "Another target initialization is active")
            guard.commit()
            try:
                if guard.scalar(
                    text("""SELECT EXISTS(SELECT 1 FROM pg_class c
                    JOIN pg_namespace n ON n.oid=c.relnamespace
                    WHERE n.nspname NOT IN ('pg_catalog','information_schema')
                    AND n.nspname NOT LIKE 'pg_toast%'
                    AND c.relkind IN ('r','p','v','m','S','f'))""")
                ):
                    raise BackendError(
                        "RESTORE_TARGET_NOT_EMPTY", "Existing databases are never overwritten"
                    )
                guard.commit()
                target = new_private_directory(destination)
                write_private_file(target / "incomplete.json", '{"operation":"restore"}\n')
                pg_tool(
                    "pg_restore",
                    [
                        "--no-owner",
                        "--no-acl",
                        "--exit-on-error",
                        "--single-transaction",
                        "--dbname=" + str(parsed.database),
                        str(backup_directory.absolute() / "database.dump"),
                    ],
                    url,
                    binary_dir,
                )
                with guard.begin():
                    if (
                        guard.scalar(text("SELECT version_num FROM fea.alembic_version"))
                        != manifest.schema_revision
                    ):
                        raise BackendError("RESTORE_SCHEMA_INVALID", "Restored schema differs")
                    if manifest.schema_revision != HEAD:
                        # The archive remains unchanged; only this fresh isolated target
                        # receives the packaged, additive forward migrations.
                        upgrade_connection(guard)
                        if (
                            guard.scalar(text("SELECT version_num FROM fea.alembic_version"))
                            != HEAD
                        ):
                            raise BackendError("RESTORE_SCHEMA_INVALID", "Target upgrade differs")
                    if guard.scalar(
                        text("""SELECT EXISTS(SELECT 1 FROM fea.analysis_jobs
                        WHERE state IN ('running','cancel_requested')
                        OR active_attempt_id IS NOT NULL)""")
                    ):
                        raise BackendError(
                            "RESTORE_ACTIVE_LEASE", "Backup contains active ownership"
                        )
                    if guard.scalar(
                        text("""SELECT EXISTS(SELECT 1 FROM fea.model_revisions
                        WHERE content_hash <> 'sha256:' || encode(sha256(canonical_bytes),'hex')
                           OR source_hash <> 'sha256:' || encode(sha256(source_bytes),'hex'))""")
                    ):
                        raise BackendError("RESTORE_HASH_INVALID", "Revision bytes differ")
                    for payload in guard.execute(
                        text("SELECT payload FROM fea.result_sets"),
                        execution_options={"stream_results": True, "yield_per": 100},
                    ).scalars():
                        parse_published_result(payload)
                    for payload in guard.execute(
                        text("SELECT payload FROM fea.analysis_plans"),
                        execution_options={"stream_results": True, "yield_per": 100},
                    ).scalars():
                        plan = AnalysisPlan.model_validate(payload)
                        if plan_hash(plan) != plan.plan_hash:
                            raise BackendError("RESTORE_HASH_INVALID", "Frozen plan hash differs")
                    retained = guard.execute(
                        text("""SELECT storage_key,store_id,checksum,byte_length
                        FROM fea.artifacts WHERE state IN ('staged','published','corrupt')
                        LIMIT 10001""")
                    ).all()
                    expected = {
                        (item.key, manifest.store_id, item.checksum, item.byte_length)
                        for item in manifest.objects
                    }
                    if len(retained) != len(expected) or set(retained) != expected:
                        raise BackendError(
                            "RESTORE_REFERENCE_INVALID", "Dump and object manifest differ"
                        )
                    references = inventory(
                        guard, manifest.store_id, code="RESTORE_REFERENCE_INVALID"
                    )
                    if manifest.references is not None and references != manifest.references:
                        raise BackendError(
                            "RESTORE_REFERENCE_INVALID", "Retained dependency inventory differs"
                        )
                    # PostgreSQL constraints/FKs are restored and validated by pg_restore.
                    guard.execute(text("DELETE FROM fea.runtime_services"))
                    roles = provision_roles(guard, parsed)
                blobs = LocalArtifactStore(
                    target / "data/artifacts", max_bytes=manifest.artifact_max_bytes
                )
                source = LocalArtifactStore(
                    backup_directory / "objects", max_bytes=manifest.artifact_max_bytes
                )
                for item in manifest.objects:
                    with source._open(source._path(item.key)) as file:
                        copied = blobs.put_new(item.key, file)
                    if (copied.checksum, copied.byte_length) != (item.checksum, item.byte_length):
                        raise BackendError("RESTORE_HASH_INVALID", "Restored bytes differ")
                write_private_file(blobs.root / ".store-id", manifest.store_id + "\n")
                assert blobs.store_id == manifest.store_id
            finally:
                guard.rollback()
                guard.execute(text("SELECT pg_advisory_unlock(4218917001)"))
                guard.commit()
        assert target is not None
        issued = IdentityAdministrator(engine).rotate_local(
            credential_id,
            deliver=lambda value: write_credential_file(target / "credential.json", value),
        )
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE fea.auth_credentials SET revoked_at=clock_timestamp() WHERE id<>:id"),
                dict(id=issued.credential_id),
            )
            conn.execute(
                text(
                    "UPDATE fea.identity_bindings SET active=false WHERE issuer<>'local://single-user'"
                )
            )
            audit(
                conn,
                "restore",
                dict(objects=len(manifest.objects), source_dump=manifest.dump_checksum),
            )
        write_runtime_config(target, settings, manifest.engines, roles, issued.tenant_id)
        # Preserve backed-up server limits without storing any source credentials.
        with (target / ".env").open("a", encoding="utf-8") as env:
            for name, value in (
                ("FEA_QUEUE_POLICY", manifest.queue_policy.model_dump_json()),
                ("FEA_ARTIFACT_MAX_BYTES", str(manifest.artifact_max_bytes)),
                ("FEA_ANALYSIS_WALL_TIME_SECONDS", str(manifest.wall_seconds)),
                ("FEA_ANALYSIS_MEMORY_MIB", str(manifest.memory_mib)),
                ("FEA_ANALYSIS_MAX_DOFS", str(manifest.max_dofs)),
            ):
                env.write(name + "=" + json.dumps(value) + "\n")
        (target / "incomplete.json").unlink()
        return dict(
            status="restored",
            objects=len(manifest.objects),
            elapsed_seconds=perf_counter() - started,
            credential_file=str(target / "credential.json"),
            env_file=str(target / ".env"),
            references=references.model_dump(mode="json"),
        )
    finally:
        engine.dispose()
