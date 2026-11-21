"""Installed-only modal-history lifecycle acceptance for owned disposable databases."""

import argparse
import hashlib
import importlib.metadata as metadata
import io
import json
import sys
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from uuid import UUID, uuid4


def audit(workspace, wheel, expected):
    from alembic.script import ScriptDirectory

    import fea_backend
    from fea_backend.infrastructure.backup.common import HEAD
    from fea_backend.infrastructure.db.migrate import migration_config
    from fea_backend.solvers.native.advanced3d.common import source_hash

    package = Path(fea_backend.__file__).resolve().parent
    assert package == Path(sys.prefix).resolve() / "Lib/site-packages/fea_backend"
    assert source_hash() == expected
    source = workspace / "backend/src/fea_backend"
    files = {p.relative_to(source).as_posix(): p.read_bytes() for p in source.rglob("*.py")}
    source_count = len(files)
    assert {
        p.relative_to(package).as_posix()
        for p in package.rglob("*.py")
        if "_migrations" not in p.parts
    } == set(files)
    migrations = workspace / "backend/migrations"
    files.update(
        {
            "_migrations/" + p.relative_to(migrations).as_posix(): p.read_bytes()
            for p in migrations.rglob("*.py")
        }
    )
    files["_migrations/alembic.ini"] = (workspace / "backend/alembic.ini").read_bytes()
    files["_migrations/script.py.mako"] = (migrations / "script.py.mako").read_bytes()
    with zipfile.ZipFile(wheel) as archive:
        for name, data in files.items():
            assert archive.read("fea_backend/" + name) == data == (package / name).read_bytes()
    config = migration_config()
    assert (
        Path(config.get_main_option("script_location"))
        .resolve()
        .is_relative_to(package / "_migrations")
    )
    assert ScriptDirectory.from_config(config).get_current_head() == HEAD
    direct = json.loads(
        (package.parent / "fea_backend-0.1.0.dist-info/direct_url.json").read_text()
    )
    assert not direct.get("dir_info", {}).get("editable", False)
    assert not list(package.parent.glob("*.egg-link"))
    assert {p.name for p in package.parent.glob("*.pth")} <= {"_virtualenv.pth"}
    distributions = sorted((d.metadata["Name"], d.version) for d in metadata.distributions())
    seeded = json.loads((wheel.parent.parent / "dependency-seed.json").read_text())
    expected_distributions = sorted(
        [(d["name"], d["version"]) for d in seeded["distributions"]] + [("fea-backend", "0.1.0")]
    )
    assert distributions == expected_distributions
    return dict(
        package=str(package),
        python=sys.executable,
        runtime_source_hash=expected,
        wheel_checksum="sha256:" + hashlib.sha256(wheel.read_bytes()).hexdigest(),
        source_count=source_count,
        audited_files=len(files),
        packaged_migration_head=HEAD,
        files_sha256={k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
        distributions=distributions,
        dependency_method=seeded["method"],
    )


def tick(settings):
    from fea_backend.workers.__main__ import run

    output = io.StringIO()
    with redirect_stdout(output):
        run(settings, once=True)
    return json.loads(output.getvalue())


def restore_history(config):
    from fastapi.testclient import TestClient

    from fea_backend.api.app import create_app
    from fea_backend.config import Settings
    from fea_backend.infrastructure.backup.common import HEAD, checksum, local_url
    from fea_backend.infrastructure.backup.restore import restore
    from fea_backend.infrastructure.backup.snapshot import backup, inspect_backup
    from fea_backend.infrastructure.db.engine import make_engine

    assert local_url(config["target_url"]).database.startswith("fea_test_recovery_")
    archive, destination = Path(config["archive"]), Path(config["destination"])
    source_settings = Settings(_env_file=None, **config["settings"])
    engine = make_engine(config["source_url"], pool_size=1, max_overflow=0)
    try:
        saved = backup(
            engine, config["source_url"], source_settings, archive, Path(config["pg_bin"])
        )
    finally:
        engine.dispose()
    manifest = inspect_backup(archive)
    assert manifest.schema_revision == HEAD and manifest.references is not None
    before = checksum(archive / "manifest.json")
    restored = restore(
        config["target_url"],
        archive,
        destination,
        UUID(config["credential_id"]),
        Path(config["pg_bin"]),
    )
    assert restored["references"] == manifest.references.model_dump(mode="json")
    assert before == checksum(archive / "manifest.json")
    fresh = json.loads((destination / "credential.json").read_text(encoding="utf-8"))
    settings = Settings(_env_file=destination / ".env")
    headers = {"Authorization": "Bearer " + fresh["token"]}
    old_headers = {"Authorization": "Bearer " + config["old_token"]}
    prefix = config["prefix"]
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401
        base = prefix + "/results/" + config["modal_result_id"]
        summary = client.get(base + "/modal-summary", headers=headers)
        assert summary.status_code == 200 and summary.json() == config["modal_summary"]
        endpoint = prefix + "/history-jobs/" + config["history_id"]
        response = client.get(endpoint, headers=headers)
        assert response.status_code == 200 and response.json() == config["history_status"]
        response = client.get(endpoint + "/metadata", headers=headers)
        assert response.status_code == 200 and response.json() == config["metadata"]
        for page in config["pages"]:
            response = client.post(endpoint + "/samples", headers=headers, json=page["body"])
            assert response.status_code == 200 and response.json() == page["expected"]
        pending = prefix + "/history-jobs/" + config["pending_id"]
        assert client.get(pending, headers=headers).json()["job"]["state"] == "queued"
        assert tick(settings) == dict(status="idle", job_id=None)
        pending_status = client.get(pending, headers=headers).json()
        assert pending_status["job"]["state"] == "cancelled"
        assert pending_status["job"]["error_code"] == "AUTHORIZATION_REVOKED"
        assert pending_status["job"]["attempt_count"] == pending_status["job"]["reserved_ms"] == 0
        assert pending_status["output"] is None
        response = client.post(base + "/history-review", headers=headers, json=config["query"])
        assert response.status_code == 200, response.text
        body = dict(
            query=config["query"],
            expected_review_hash=response.json()["review_hash"],
            wall_time_seconds=60,
            memory_mib=512,
        )
        assert (
            client.post(
                base + "/history-jobs",
                headers={**old_headers, "Idempotency-Key": "old-" + uuid4().hex},
                json=body,
            ).status_code
            == 401
        )
        response = client.post(
            base + "/history-jobs",
            headers={**headers, "Idempotency-Key": "fresh-" + uuid4().hex},
            json=body,
        )
        assert response.status_code == 202, response.text
        job_id = response.json()["job"]["job_id"]
        assert tick(settings) == dict(status="processed", job_id=job_id)
        fresh_endpoint = prefix + "/history-jobs/" + job_id
        status = client.get(fresh_endpoint, headers=headers).json()
        assert status["job"]["state"] == "succeeded", status
        assert status["job"]["attempt_count"] == 1 and status["job"]["reserved_ms"] == 0
        assert status["output"]["task_hash"] == config["history_status"]["output"]["task_hash"]
        assert (
            status["output"]["modal_raw_hash"]
            == config["history_status"]["output"]["modal_raw_hash"]
        )
        # The compact receipt binds AdvancedTaskContext, including this attempt's
        # remaining wall budget. A new execution may therefore have a different
        # whole-artifact checksum; every numerical tile must still be identical.
        assert (
            status["output"]["index"]["blocks"]
            == config["history_status"]["output"]["index"]["blocks"]
        )
        fresh_checksum = status["output"]["artifact"]["checksum"]
        response = client.get(fresh_endpoint + "/metadata", headers=headers)
        assert response.status_code == 200
        assert response.json()["artifact_checksum"] == fresh_checksum
        assert {
            k: v for k, v in response.json().items() if k not in {"job_id", "artifact_checksum"}
        } == {
            k: v for k, v in config["metadata"].items() if k not in {"job_id", "artifact_checksum"}
        }
        for page in config["pages"]:
            response = client.post(fresh_endpoint + "/samples", headers=headers, json=page["body"])
            assert response.status_code == 200
            assert response.json()["artifact_checksum"] == fresh_checksum
            assert {
                k: v for k, v in response.json().items() if k not in {"job_id", "artifact_checksum"}
            } == {
                k: v
                for k, v in page["expected"].items()
                if k not in {"job_id", "artifact_checksum"}
            }
        assert checksum(archive / "manifest.json") == before
    return dict(
        backup_objects=saved["objects"],
        restore_objects=restored["objects"],
        manifest_references=manifest.references.model_dump(mode="json"),
        archive_unchanged=True,
        modal_summary_exact=True,
        history_status_exact=True,
        history_metadata_exact=True,
        exact_slice_readbacks=len(config["pages"]),
        old_credentials_rejected=True,
        queued_old_authority_cancelled_without_attempt=True,
        fresh_authority_reanalysis=True,
        fresh_job_id=job_id,
        fresh_task_hash=status["output"]["task_hash"],
        fresh_artifact_checksum=status["output"]["artifact"]["checksum"],
        original_artifact_checksum=config["history_status"]["output"]["artifact"]["checksum"],
        all_numerical_tile_checksums_exact=True,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--expected-source", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--action", choices=["worker", "restore"], required=True)
    args = parser.parse_args()
    from fea_backend.native_policy import imported_vendor_modules, install

    install()
    evidence = audit(args.workspace.resolve(), args.wheel.resolve(), args.expected_source)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    from fea_backend.infrastructure.backup.common import local_url

    assert local_url(config["source_url"]).database.startswith("fea_test_")
    if args.action == "worker":
        from fea_backend.cli import main as cli

        output = io.StringIO()
        with redirect_stdout(output):
            code = cli(["worker", "--once", "--env-file", config["env_file"]])
        assert code == 0
        record = json.loads(output.getvalue())
        assert record["status"] == "processed", record
        evidence["worker_cli_record"] = record
    else:
        evidence.update(restore_history(config))
    assert not imported_vendor_modules()
    evidence.update(
        status="passed", action=args.action, vendor_modules_imported=imported_vendor_modules()
    )
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(evidence, stream, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
