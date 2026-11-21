"""Real isolated modal backup/restore preserves typed queries and rotates authority."""

import json
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.backup.restore import restore
from fea_backend.infrastructure.backup.snapshot import backup, inspect_backup
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.runtime.bootstrap import initialize
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.workers.__main__ import run as run_worker
from tests.contracts.test_modal_pipeline import modal_request
from tests.integration.db.test_recovery import PG_BIN, empty_database, publish

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.windows_process,
    pytest.mark.usefixtures("queue_engine"),
]


def capture(client, headers, base):
    summary = client.get(base + "/modal-summary", headers=headers)
    assert summary.status_code == 200, summary.text
    shapes = client.post(
        base + "/modal-shapes", headers=headers, json=dict(mode_id="mode:1", limit=1000)
    )
    assert shapes.status_code == 200, shapes.text
    assert shapes.json()["next_offset"] is None
    geometry = client.get(base + "/modal-geometry", headers=headers)
    assert geometry.status_code == 200, geometry.text
    assert geometry.headers["Cache-Control"] == "private, no-store"
    assert geometry.json()["geometry_hash"] is not None
    context = client.get(base + "/modal-context", headers=headers)
    trace = client.post(base + "/modal-contributions", headers=headers, json=dict(limit=200))
    assert context.status_code == trace.status_code == 200
    assert context.json()["mass"]["dependency_hash"]
    return dict(
        summary=summary.json(),
        shapes=shapes.json(),
        geometry=geometry.json(),
        context=context.json(),
        trace=trace.json(),
    )


def test_modal_backup_restore_query_and_tombstone(admin_url, tmp_path):
    with empty_database(admin_url) as source_url, empty_database(admin_url) as target_url:
        source = tmp_path / "source"
        initialize(source, source_url, ("native-modal-3d",))
        settings = Settings(_env_file=source / ".env")
        credential = json.loads((source / "credential.json").read_text())
        headers = {"Authorization": "Bearer " + credential["token"]}
        operator = make_engine(source_url)
        try:
            with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
                prefix, job_id, _ = publish(
                    client,
                    headers,
                    credential["tenant_id"],
                    CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json"),
                    request_factory=lambda *_: modal_request().model_dump(mode="json"),
                )
                run_worker(settings, once=True)
                overview = client.get(
                    prefix + f"/analysis-jobs/{job_id}/modal-result", headers=headers
                )
                assert overview.status_code == 200, overview.text
                base = prefix + "/results/" + overview.json()["result_id"]
                before = capture(client, headers, base)
                rejected = client.post(
                    base + "/exports",
                    headers={**headers, "Idempotency-Key": "r11-no-static-modal-export"},
                    json=dict(format="json", query=dict(field="nodal_translation")),
                )
                assert (
                    rejected.status_code == 422
                    and rejected.json()["code"] == "EXPORT_ANALYSIS_UNSUPPORTED"
                )
                archive = tmp_path / "backup"
                backup(operator, source_url, settings, archive, PG_BIN)
                manifest = inspect_backup(archive)
                assert manifest.references.results == 1 and manifest.references.indexed_results == 0
                assert manifest.references.export_jobs == 0
            destination = tmp_path / "restored"
            restored = restore(
                target_url, archive, destination, UUID(credential["credential_id"]), PG_BIN
            )
            assert restored["references"] == manifest.references.model_dump(mode="json")
            target_settings = Settings(_env_file=destination / ".env")
            fresh = json.loads((destination / "credential.json").read_text())
            fresh_headers = {"Authorization": "Bearer " + fresh["token"]}
            with TestClient(create_app(target_settings), base_url="http://127.0.0.1") as client:
                assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
                assert capture(client, fresh_headers, base) == before
                assert client.delete(base, headers=fresh_headers).status_code == 204
                assert client.get(base + "/modal-summary", headers=fresh_headers).status_code == 404
                assert client.get(base + "/modal-context", headers=fresh_headers).status_code == 404
                assert (
                    client.get(base + "/modal-geometry", headers=fresh_headers).status_code == 404
                )
                assert (
                    client.post(
                        base + "/modal-shapes", headers=fresh_headers, json=dict(mode_id="mode:1")
                    ).status_code
                    == 404
                )
        finally:
            operator.dispose()
