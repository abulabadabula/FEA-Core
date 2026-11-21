"""Actual PostgreSQL dump/restore + private files + recovered P1 query/reanalysis."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import text
from sqlalchemy.engine import make_url

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from fea_backend.infrastructure.backup.restore import restore
from fea_backend.infrastructure.backup.snapshot import backup, inspect_backup
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.runtime.bootstrap import initialize
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.workers.__main__ import run as run_worker
from tests.evidence import completion_evidence
from tests.integration.db.test_deployment import cli

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.windows_process,
    pytest.mark.usefixtures("queue_engine"),
]
ROOT = Path(__file__).resolve().parents[3]
PG_BIN = Path(os.environ.get("FEA_PG_BIN", ROOT / ".tools/postgresql/pgsql/bin"))


@contextmanager
def empty_database(admin_url):
    base = make_url(admin_url).set(database="postgres")
    name = "fea_test_recovery_" + uuid4().hex
    with psycopg.connect(base.render_as_string(hide_password=False), autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        yield make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    finally:
        with psycopg.connect(base.render_as_string(hide_password=False), autocommit=True) as conn:
            roles = conn.execute(
                """SELECT DISTINCT r.rolname FROM pg_shdepend d
                JOIN pg_roles r ON r.oid=d.refobjid WHERE d.refclassid='pg_authid'::regclass
                AND d.dbid=(SELECT oid FROM pg_database WHERE datname=%s)
                AND (r.rolname LIKE 'fea_api_%%' OR r.rolname LIKE 'fea_worker_%%')""",
                (name,),
            ).fetchall()
            assert name.startswith("fea_test_recovery_")
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
            for (role,) in roles:
                conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


def publish(client, headers, tenant, document, *, request_factory=None):
    project = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"tenant_id": tenant, "name": "Recovery synthetic"},
    )
    assert project.status_code == 201, project.text
    project_id = project.json()["project_id"]
    prefix = "/api/v1/projects/" + project_id
    created = client.post(
        prefix + "/models",
        headers=headers,
        json={"name": "Recovered beam", "dimension": document["dimension"]},
    )
    assert created.status_code == 201, created.text
    branch = created.json()["branch"]["branch_id"]
    source = dict(
        source_document=json.dumps(document), source_profile="canonical-si/1", base_revision_id=None
    )
    draft = client.post(prefix + f"/branches/{branch}/drafts", headers=headers, json=source)
    assert draft.status_code == 201, draft.text
    revision = client.post(
        prefix + f"/branches/{branch}/revisions",
        headers={**headers, "If-Match": created.headers["ETag"]},
        json={
            **source,
            "draft_id": draft.json()["draft"]["draft_id"],
            "draft_etag": draft.headers["ETag"],
        },
    )
    assert revision.status_code == 201, revision.text
    plan = client.post(
        prefix + "/analysis-plans",
        headers=headers,
        json={
            "revision_id": revision.json()["revision"]["revision_id"],
            "request": request_factory(client, prefix, revision.json()["revision"]["revision_id"])
            if request_factory is not None
            else {
                "analysis": {
                    "kind": "linear_static",
                    "case_ids": ["case:1"],
                    "output_fields": ["nodal_translation"],
                    "wall_time_seconds": 120,
                    "memory_mib": 512,
                },
                "settings": {"postprocessing": {}},
            },
        },
    )
    assert plan.status_code == 201, plan.text
    body = dict(
        plan_id=plan.json()["plan"]["plan_id"], expected_plan_hash=plan.json()["plan"]["plan_hash"]
    )
    submitted = client.post(
        prefix + "/analysis-jobs",
        headers={**headers, "Idempotency-Key": "recovery-original-job"},
        json=body,
    )
    assert submitted.status_code == 202, submitted.text
    return prefix, submitted.json()["job_id"], body


@pytest.mark.windows_process
@pytest.mark.parametrize("dimension", [2, 3])
def test_real_backup_restore_preserves_results_and_reanalysis_without_duplicate_charge(
    admin_url, tmp_path, cantilever, dimension
):
    with empty_database(admin_url) as source_url, empty_database(admin_url) as target_url:
        directory = tmp_path / "source"
        initialize(directory, source_url, ("native-2d", "native-3d"))
        source_config = (directory / ".env").read_bytes()
        settings = Settings(_env_file=directory / ".env")
        identity = json.loads((directory / "credential.json").read_text())
        headers = {"Authorization": "Bearer " + identity["token"]}
        operator = make_engine(source_url)
        try:
            with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
                document = (
                    cantilever
                    if dimension == 2
                    else CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json")
                )
                prefix, job_id, body = publish(client, headers, identity["tenant_id"], document)
                run_worker(settings, once=True)
                before = client.get(prefix + f"/analysis-jobs/{job_id}/result", headers=headers)
                assert before.status_code == 200, before.text
                result_base = prefix + f"/results/{before.json()['result_id']}"
                chunks_before = client.get(result_base + "/chunks", headers=headers)
                assert chunks_before.status_code == 200
                assert chunks_before.json()["index"]["version"] == "fea-indexed-npy/1"
                block_before = client.get(result_base + "/chunks/0", headers=headers)
                assert block_before.status_code == 200
                with operator.connect() as conn:
                    spent = conn.scalar(
                        text("SELECT spent_ms FROM fea.analysis_jobs WHERE id=:id"),
                        dict(id=UUID(job_id)),
                    )
                pending = client.post(
                    prefix + "/analysis-jobs",
                    headers={**headers, "Idempotency-Key": "recovery-pending-job"},
                    json=body,
                )
                assert pending.status_code == 202, pending.text
                saved = backup(operator, source_url, settings, tmp_path / "backup", PG_BIN)
                assert saved["objects"] == 3
                assert inspect_backup(tmp_path / "backup").objects
            destination = tmp_path / "restored"
            restored_cli = cli(
                "restore",
                "--source",
                tmp_path / "backup",
                "--destination",
                destination,
                "--credential-id",
                identity["credential_id"],
                "--pg-bin",
                PG_BIN,
                env={**os.environ, "FEA_MAINTENANCE_DATABASE_URL": target_url},
                timeout=120,
            )
            assert restored_cli.returncode == 0, restored_cli.stdout + restored_cli.stderr
            assert target_url not in restored_cli.stdout + restored_cli.stderr
            outcome = json.loads(restored_cli.stdout)
            assert outcome["status"] == "restored"
            restored = Settings(_env_file=destination / ".env")
            new_identity = json.loads((destination / "credential.json").read_text())
            new_headers = {"Authorization": "Bearer " + new_identity["token"]}
            assert new_identity["token"] != identity["token"]
            with TestClient(create_app(restored), base_url="http://127.0.0.1") as client:
                assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
                actual = client.get(prefix + f"/analysis-jobs/{job_id}/result", headers=new_headers)
                assert actual.status_code == 200 and actual.json() == before.json()
                chunks_after = client.get(result_base + "/chunks", headers=new_headers)
                assert (
                    chunks_after.status_code == 200 and chunks_after.json() == chunks_before.json()
                )
                block_after = client.get(result_base + "/chunks/0", headers=new_headers)
                assert (
                    block_after.status_code == 200 and block_after.content == block_before.content
                )
                evidence = dict(
                    dimension=dimension,
                    objects=saved["objects"],
                    encoding="fea-indexed-npy/1",
                    directory=chunks_after.json(),
                    restored_block_checksum=block_after.headers["X-Content-SHA256"],
                    original_credentials_rejected=True,
                )
                (completion_evidence("R08") / f"backup-restored-{dimension}d.json").write_text(
                    json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
                )
                result_id = actual.json()["result_id"]
                values = client.post(
                    prefix + f"/results/{result_id}/queries",
                    headers=new_headers,
                    json={"field": "nodal_translation", "components": ["UY"]},
                )
                assert values.status_code == 200, values.text
                tip = next(
                    row
                    for row in values.json()["rows"]
                    if row["entity_id"] == ("node:2" if dimension == 2 else "node:j")
                )
                expected = -1000 * 3**3 / (3 * 200e9 * (8.33e-6 if dimension == 2 else 8e-6))
                assert tip["components"][0] == pytest.approx(expected, rel=1e-11, abs=1e-12)
                replay = client.post(
                    prefix + "/analysis-jobs",
                    headers={**new_headers, "Idempotency-Key": "recovery-original-job"},
                    json=body,
                )
                assert replay.status_code == 202 and replay.json()["job_id"] == job_id
                # --once performs one bounded queue pass. First reconcile the revoked
                # pending owner, then submit a newly authorized calculation below.
                run_worker(restored, once=True)
                control = make_engine(target_url)
                try:
                    with control.connect() as conn:
                        assert (
                            conn.scalar(
                                text("SELECT spent_ms FROM fea.analysis_jobs WHERE id=:id"),
                                dict(id=UUID(job_id)),
                            )
                            == spent
                        )
                        assert conn.scalar(text("SELECT count(*) FROM fea.runtime_services")) == 0
                    rerun = client.post(
                        prefix + "/analysis-jobs",
                        headers={**new_headers, "Idempotency-Key": "recovery-new-analysis"},
                        json=body,
                    )
                    assert rerun.status_code == 202, rerun.text
                    run_worker(restored, once=True)
                    assert (
                        client.get(
                            prefix + f"/analysis-jobs/{rerun.json()['job_id']}", headers=new_headers
                        ).json()["state"]
                        == "succeeded"
                    )
                    with control.connect() as conn:
                        assert conn.scalar(text("SELECT count(*) FROM fea.result_sets")) == 2
                        pending_row = conn.execute(
                            text(
                                "SELECT state,reserved_ms,spent_ms "
                                "FROM fea.analysis_jobs WHERE id=:id"
                            ),
                            dict(id=UUID(pending.json()["job_id"])),
                        ).one()
                        assert pending_row[0] in {"failed", "cancelled"} and pending_row[1:] == (
                            0,
                            0,
                        )
                finally:
                    control.dispose()
            assert (directory / ".env").read_bytes() == source_config
            with TestClient(create_app(settings), base_url="http://127.0.0.1") as original_client:
                assert original_client.get("/api/v1/auth/me", headers=headers).status_code == 200
            with pytest.raises(BackendError) as existing:
                restore(
                    target_url,
                    tmp_path / "backup",
                    tmp_path / "must-not-create",
                    UUID(identity["credential_id"]),
                    PG_BIN,
                )
            assert existing.value.code == "RESTORE_TARGET_NOT_EMPTY"
            assert not (tmp_path / "must-not-create").exists()
            (tmp_path / "recovery-acceptance.json").write_text(
                json.dumps(
                    dict(
                        dimension=dimension,
                        backup_seconds=saved["elapsed_seconds"],
                        restore_seconds=outcome["elapsed_seconds"],
                        preserved_job=job_id,
                        recomputed_job=rerun.json()["job_id"],
                        objects=3,
                        old_token_rejected=True,
                        independent_tip_uy=tip["components"][0],
                        historical_spent_ms=spent,
                    )
                ),
                encoding="utf-8",
            )
        finally:
            operator.dispose()


def test_corrupt_dump_is_rejected_before_restore_target_mutation(admin_url, tmp_path):
    with empty_database(admin_url) as source_url, empty_database(admin_url) as target_url:
        directory = tmp_path / "source"
        initialize(directory, source_url, ("native-2d",))
        settings = Settings(_env_file=directory / ".env")
        identity = json.loads((directory / "credential.json").read_text())
        with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
            project = client.post(
                "/api/v1/projects",
                headers={"Authorization": "Bearer " + identity["token"]},
                json={"tenant_id": identity["tenant_id"], "name": "GC CLI synthetic"},
            )
            assert project.status_code == 201, project.text
        gc_args = [
            "gc",
            "--env-file",
            directory / ".env",
            "--tenant-id",
            identity["tenant_id"],
            "--project-id",
            project.json()["project_id"],
        ]
        dry = cli(*gc_args, env={**os.environ, "FEA_MAINTENANCE_DATABASE_URL": source_url})
        assert dry.returncode == 0 and json.loads(dry.stdout)["status"] == "dry_run"
        applied = cli(
            *gc_args, "--apply", env={**os.environ, "FEA_MAINTENANCE_DATABASE_URL": source_url}
        )
        assert applied.returncode == 0 and json.loads(applied.stdout)["status"] == "collected"
        result = cli(
            "backup",
            "--env-file",
            directory / ".env",
            "--destination",
            tmp_path / "backup",
            "--pg-bin",
            PG_BIN,
            env={**os.environ, "FEA_MAINTENANCE_DATABASE_URL": source_url},
            timeout=120,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        verified = cli("inspect-backup", "--source", tmp_path / "backup")
        assert verified.returncode == 0 and json.loads(verified.stdout)["status"] == "verified"
        with (tmp_path / "backup/database.dump").open("ab") as dump:
            dump.write(b"corruption")
        with pytest.raises(BackendError) as failure:
            restore(
                target_url,
                tmp_path / "backup",
                tmp_path / "restored",
                UUID(identity["credential_id"]),
                PG_BIN,
            )
        assert (
            failure.value.code == "BACKUP_CHECKSUM_INVALID" and not (tmp_path / "restored").exists()
        )


def test_backup_refuses_a_real_active_attempt_before_creating_destination(
    admin_url, tmp_path, cantilever
):
    from fea_backend.infrastructure.db.queue import PostgresWorkerQueue

    with empty_database(admin_url) as source_url:
        directory = tmp_path / "source"
        initialize(directory, source_url, ("native-2d",))
        settings = Settings(_env_file=directory / ".env")
        identity = json.loads((directory / "credential.json").read_text())
        engine = make_engine(source_url)
        queue_engine = make_engine(settings.worker_database_url.get_secret_value())
        try:
            app = create_app(settings)
            with TestClient(app, base_url="http://127.0.0.1") as client:
                publish(
                    client,
                    {"Authorization": "Bearer " + identity["token"]},
                    identity["tenant_id"],
                    cantilever,
                )
                queue = PostgresWorkerQueue(queue_engine, settings.queue_policy)
                lease = queue.claim(uuid4(), app.state.jobs.check_execution)
                assert lease is not None
                with pytest.raises(BackendError) as busy:
                    backup(engine, source_url, settings, tmp_path / "backup", PG_BIN)
                assert busy.value.code == "MAINTENANCE_NOT_QUIESCENT"
                assert not (tmp_path / "backup").exists()
        finally:
            queue_engine.dispose()
            engine.dispose()
