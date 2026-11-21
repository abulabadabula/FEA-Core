"""Native indexed packs, mesh inputs and durable exports across isolated recovery."""

import hashlib
import json
import os
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from fea_backend.infrastructure.backup.restore import restore
from fea_backend.infrastructure.backup.snapshot import backup, inspect_backup
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.runtime.bootstrap import initialize
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.__main__ import run as run_worker
from tests.contracts.test_r06_surfaces import frontend_requests
from tests.evidence import completion_evidence
from tests.integration.db.test_deployment import cli
from tests.integration.db.test_r10_mesh import source_model
from tests.integration.db.test_recovery import PG_BIN, empty_database, publish

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.windows_process,
    pytest.mark.usefixtures("queue_engine"),
]


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def mesh_request(headers, tmp_path):
    def build(client, prefix, revision):
        endpoint = prefix + f"/revisions/{revision}"
        settings = dict(
            generator="generate", generator_version="structured-cartesian/1", target_size_m=0.4
        )
        preview = client.post(endpoint + "/mesh-validation", headers=headers, json=settings)
        assert preview.status_code == 200, preview.text
        generated = preview.json()["mesh"]["generation"]["generated_model"]
        saved = client.post(endpoint + "/meshes", headers=headers, json=settings)
        assert saved.status_code == 201, saved.text
        mesh = saved.json()
        request = frontend_requests(
            [CanonicalModel.model_validate(generated)],
            production_registry(("native-plane-2d",)),
            tmp_path / "request.json",
        )[0].model_dump(mode="json")
        request["settings"]["mesh"] = dict(
            artifact_id=mesh["artifact"]["artifact_id"], mesh_hash=mesh["mesh_hash"]
        )
        request["settings"]["compiler"] = preview.json()["mesh"]["compiler_settings"]
        return request

    return build


def capture(client, headers, result_base):
    summary = client.get(result_base + "/summary", headers=headers)
    assert summary.status_code == 200, summary.text
    directory = client.get(result_base + "/chunks", headers=headers)
    assert directory.status_code == 200, directory.text
    chunks = {}
    for index, _ in enumerate(directory.json()["index"]["blocks"]):
        block = client.get(result_base + f"/chunks/{index}", headers=headers)
        assert block.status_code == 200, block.text
        assert sha(block.content) == block.headers["X-Content-SHA256"]
        chunks[index] = sha(block.content)
    query = client.post(
        result_base + "/queries",
        headers=headers,
        json={"field": "nodal_translation", "components": ["UY"], "limit": 200},
    )
    assert query.status_code == 200 and query.json()["rows"], query.text
    return dict(
        summary=summary.json(), directory=directory.json(), chunks=chunks, query=query.json()
    )


@pytest.mark.parametrize("kind", ["2d", "3d", "mesh"])
def test_reference_inventory_roundtrip_exports_blocks_and_pending_authority(
    admin_url, tmp_path, cantilever, kind, browser_observer=None
):
    engines = ({"2d": "native-2d", "3d": "native-3d", "mesh": "native-plane-2d"}[kind],)
    with empty_database(admin_url) as source_url, empty_database(admin_url) as target_url:
        source = tmp_path / "source"
        initialize(source, source_url, engines)
        settings = Settings(_env_file=source / ".env")
        identity = json.loads((source / "credential.json").read_text())
        headers = {"Authorization": "Bearer " + identity["token"]}
        operator = make_engine(source_url)
        try:
            document = (
                cantilever
                if kind == "2d"
                else CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json")
                if kind == "3d"
                else source_model("plane-stress").model_dump(mode="json")
            )
            with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
                prefix, job_id, body = publish(
                    client,
                    headers,
                    identity["tenant_id"],
                    document,
                    request_factory=mesh_request(headers, tmp_path) if kind == "mesh" else None,
                )
                run_worker(settings, once=True)
                result = client.get(prefix + f"/analysis-jobs/{job_id}/result", headers=headers)
                assert result.status_code == 200, result.text
                result_base = prefix + f"/results/{result.json()['result_id']}"
                before = capture(client, headers, result_base)
                exports = {}
                for format in ("csv", "json"):
                    submitted = client.post(
                        result_base + "/exports",
                        headers={**headers, "Idempotency-Key": "r24-export-" + format},
                        json={
                            "format": format,
                            "query": {"field": "nodal_translation", "limit": 2},
                        },
                    )
                    assert submitted.status_code == 202, submitted.text
                    run_worker(settings, once=True)
                    path = submitted.headers["Location"]
                    status = client.get(path, headers=headers)
                    assert (
                        status.status_code == 200 and status.json()["job"]["state"] == "succeeded"
                    ), status.text
                    download_path = (
                        prefix
                        + "/artifacts/"
                        + status.json()["output"]["artifact"]["artifact_id"]
                        + "/download"
                    )
                    download = client.get(download_path, headers=headers)
                    assert download.status_code == 200, download.text
                    exports[path] = dict(
                        status=status.json(),
                        checksum=sha(download.content),
                        download_path=download_path,
                    )
                pending = client.post(
                    result_base + "/exports",
                    headers={**headers, "Idempotency-Key": "r24-pending-export"},
                    json={"format": "json", "query": {"field": "nodal_translation"}},
                )
                assert pending.status_code == 202, pending.text
                archive = tmp_path / "backup"
                saved = backup(operator, source_url, settings, archive, PG_BIN)
                manifest = inspect_backup(archive)
                assert manifest.schema_version == "fea-local-backup/2"
                refs = manifest.references
                assert refs is not None
                assert (
                    refs.results,
                    refs.indexed_results,
                    refs.export_jobs,
                    refs.export_outputs,
                ) == (1, 1, 3, 2)
                assert refs.mesh_plans == (1 if kind == "mesh" else 0)
                assert saved["objects"] == (6 if kind == "mesh" else 5)
            destination = tmp_path / "restored"
            outcome = cli(
                "restore",
                "--source",
                archive,
                "--destination",
                destination,
                "--credential-id",
                identity["credential_id"],
                "--pg-bin",
                PG_BIN,
                env={**os.environ, "FEA_MAINTENANCE_DATABASE_URL": target_url},
                timeout=120,
            )
            assert outcome.returncode == 0, outcome.stdout + outcome.stderr
            restored = json.loads(outcome.stdout)
            assert restored["references"] == refs.model_dump(mode="json")
            target_settings = Settings(_env_file=destination / ".env")
            fresh = json.loads((destination / "credential.json").read_text())
            fresh_headers = {"Authorization": "Bearer " + fresh["token"]}
            with TestClient(create_app(target_settings), base_url="http://127.0.0.1") as client:
                assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
                after = capture(client, fresh_headers, result_base)
                assert after == before
                if kind != "mesh":
                    tip = next(
                        row
                        for row in after["query"]["rows"]
                        if row["entity_id"] == ("node:2" if kind == "2d" else "node:j")
                    )
                    expected = -1000 * 3**3 / (3 * 200e9 * (8.33e-6 if kind == "2d" else 8e-6))
                    assert tip["components"][0] == pytest.approx(expected, rel=1e-11, abs=1e-12)
                for path, expected_export in exports.items():
                    assert (
                        client.get(path, headers=fresh_headers).json() == expected_export["status"]
                    )
                    actual = client.get(expected_export["download_path"], headers=fresh_headers)
                    assert (
                        actual.status_code == 200
                        and sha(actual.content) == expected_export["checksum"]
                    )
                run_worker(target_settings, once=True)
                status = client.get(pending.headers["Location"], headers=fresh_headers).json()
                assert status["job"]["state"] in {"failed", "cancelled"}
                assert status["job"]["reserved_ms"] == 0 and status["output"] is None
                if browser_observer is not None:
                    browser_observer(target_settings, identity, fresh, prefix, job_id, result_base)
                else:
                    assert client.delete(result_base, headers=fresh_headers).status_code == 204
                for expected_export in exports.values():
                    assert (
                        client.get(
                            expected_export["download_path"], headers=fresh_headers
                        ).status_code
                        == 404
                    )
                assert (
                    client.get(result_base + "/chunks/0", headers=fresh_headers).status_code == 404
                )
            with TestClient(create_app(settings), base_url="http://127.0.0.1") as original:
                assert original.get("/api/v1/auth/me", headers=headers).status_code == 200
                assert original.get(result_base + "/chunks/0", headers=headers).status_code == 200
            suffix = "-browser" if browser_observer is not None else ""
            (completion_evidence("R24") / f"roundtrip-{kind}{suffix}.json").write_text(
                json.dumps(
                    dict(
                        status="passed",
                        kind=kind,
                        references=refs.model_dump(mode="json"),
                        backup_seconds=saved["elapsed_seconds"],
                        restore_seconds=restored["elapsed_seconds"],
                        objects=saved["objects"],
                        chunks=before["chunks"],
                        exports=exports,
                        original_credentials_rejected=True,
                        source_unchanged=True,
                        pending_export_authority_rejected=True,
                        tombstone_downloads_hidden=True,
                    ),
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        finally:
            operator.dispose()


def test_reference_digest_mismatch_preserves_failed_target_and_source(admin_url, tmp_path):
    with empty_database(admin_url) as source_url, empty_database(admin_url) as target_url:
        source = tmp_path / "source"
        initialize(source, source_url, ("native-2d",))
        settings = Settings(_env_file=source / ".env")
        identity = json.loads((source / "credential.json").read_text())
        operator = make_engine(source_url)
        target = make_engine(target_url)
        try:
            archive = tmp_path / "backup"
            backup(operator, source_url, settings, archive, PG_BIN)
            manifest_path = archive / "manifest.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["references"]["checksum"] = "sha256:" + "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with pytest.raises(BackendError) as failure:
                restore(
                    target_url,
                    archive,
                    tmp_path / "failed",
                    UUID(identity["credential_id"]),
                    PG_BIN,
                )
            assert failure.value.code == "RESTORE_REFERENCE_INVALID"
            assert (tmp_path / "failed/incomplete.json").is_file()
            assert not (tmp_path / "failed/credential.json").exists()
            with target.connect() as conn:
                assert conn.scalar(text("SELECT count(*) FROM fea.auth_credentials")) == 1
            with operator.connect() as conn:
                assert (
                    conn.scalar(
                        text("SELECT count(*) FROM fea.auth_credentials WHERE revoked_at IS NULL")
                    )
                    == 1
                )
            (completion_evidence("R24") / "failed-restore-retained.json").write_text(
                json.dumps(
                    dict(
                        code=failure.value.code,
                        incomplete_marker_retained=True,
                        target_dump_retained=True,
                        target_credentials_not_issued=True,
                        source_unchanged=True,
                        cleanup="owned disposable database after assertions only",
                    ),
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        finally:
            target.dispose()
            operator.dispose()
