"""Installed backup/restore qualification against explicitly owned test databases."""

import argparse
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from uuid import UUID


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--expected-source", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from fea_backend.native_policy import imported_vendor_modules, install

    install()
    from fastapi.testclient import TestClient

    import fea_backend
    from fea_backend.api.app import create_app
    from fea_backend.config import Settings
    from fea_backend.infrastructure.backup.common import checksum, local_url
    from fea_backend.infrastructure.backup.restore import restore
    from fea_backend.infrastructure.backup.snapshot import backup, inspect_backup
    from fea_backend.infrastructure.db.engine import make_engine
    from fea_backend.solvers.native.advanced3d.common import source_hash
    from fea_backend.workers.__main__ import run

    package = Path(fea_backend.__file__).resolve().parent
    assert "site-packages" in package.parts and source_hash() == args.expected_source
    import runpy
    import sys

    helpers = runpy.run_path(str(Path(__file__).with_name("qualify_history_installed.py")))
    audited = helpers["audit"](
        Path(__file__).resolve().parents[2],
        Path(sys.prefix).resolve().parent / "wheels/fea_backend-0.1.0-py3-none-any.whl",
        args.expected_source,
    )
    config = json.loads(args.config.read_text(encoding="utf-8"))
    source_url, target_url = config["source_url"], config["target_url"]
    assert local_url(source_url).database.startswith("fea_test_")
    assert local_url(target_url).database.startswith("fea_test_recovery_")
    archive, destination = Path(config["archive"]), Path(config["destination"])
    settings = Settings(_env_file=None, **config["settings"])
    engine = make_engine(source_url, pool_size=1, max_overflow=0)
    try:
        saved = backup(engine, source_url, settings, archive, Path(config["pg_bin"]))
    finally:
        engine.dispose()
    manifest = inspect_backup(archive)
    from fea_backend.infrastructure.backup.common import HEAD

    assert manifest.schema_revision == HEAD and manifest.references is not None
    manifest_hash = checksum(archive / "manifest.json")
    restored = restore(
        target_url, archive, destination, UUID(config["credential_id"]), Path(config["pg_bin"])
    )
    assert restored["references"] == manifest.references.model_dump(mode="json")
    assert checksum(archive / "manifest.json") == manifest_hash
    fresh = json.loads((destination / "credential.json").read_text(encoding="utf-8"))
    target_settings = Settings(_env_file=destination / ".env")
    headers = {"Authorization": "Bearer " + fresh["token"]}
    prefix = config["prefix"]
    with TestClient(create_app(target_settings), base_url="http://127.0.0.1") as client:
        assert (
            client.get(
                "/api/v1/auth/me", headers={"Authorization": "Bearer " + config["old_token"]}
            ).status_code
            == 401
        )
        peaks = client.post(
            prefix + f"/spectrum-jobs/{config['spectrum_id']}/peaks",
            headers=headers,
            json={"limit": 100},
        )
        assert peaks.status_code == 200 and peaks.json() == config["expected_peaks"]
        csv_status = client.get(prefix + f"/spectrum-exports/{config['csv_id']}", headers=headers)
        assert csv_status.status_code == 200 and csv_status.json() == config["expected_csv_status"]
        data = client.get(
            prefix + f"/artifacts/{config['csv_artifact_id']}/download", headers=headers
        )
        assert data.status_code == 200
        import hashlib

        assert "sha256:" + hashlib.sha256(data.content).hexdigest() == config["csv_checksum"]
        waiting_url = prefix + f"/spectrum-dependencies/{config['pending_id']}"
        waiting = client.get(waiting_url, headers=headers)
        assert waiting.status_code == 200 and waiting.json()["job"]["state"] == "queued"
        assert waiting.json()["resolved"] is None
        output = io.StringIO()
        with redirect_stdout(output):
            run(target_settings, once=True)
        # Old captured authority cannot be revived by restoring its data.
        assert json.loads(output.getvalue())["status"] == "idle"
        after = client.get(waiting_url, headers=headers)
        assert after.status_code == 200
        job = after.json()["job"]
        assert job["state"] == "cancelled" and job["error_code"] == "AUTHORIZATION_REVOKED"
        assert job["attempt_count"] == 0 and job["reserved_ms"] == 0
        assert after.json()["resolved"] is None and after.json()["output"] is None
    assert not imported_vendor_modules()
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(
            {
                "status": "passed",
                "package": str(package),
                "runtime_source_hash": source_hash(),
                "backup": saved,
                "restore": {
                    k: v for k, v in restored.items() if k not in {"credential_file", "env_file"}
                },
                "schema_revision": manifest.schema_revision,
                "audit": audited,
                "old_credentials_rejected": True,
                "peaks_exact": True,
                "csv_metadata_exact": True,
                "csv_checksum": config["csv_checksum"],
                "queued_dependency_cancelled_without_attempt": True,
                "reservation_refunded": True,
                "archive_unchanged": True,
                "vendor_modules_imported": imported_vendor_modules(),
            },
            stream,
            indent=2,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
