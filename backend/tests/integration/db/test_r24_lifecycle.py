"""Actual native durable-export references must survive conservative operator GC."""

import io
import json
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from fea_backend.infrastructure.backup.gc import collect
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import completed as completed
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_r21_exports import configure, submit

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def test_gc_preserves_corrupt_durable_export_even_after_source_tombstone(
    http, jobs, completed, pipeline, admin_engine
):
    client, headers, _, app = http
    prefix, _, result = completed
    worker = configure(http, jobs)
    grouped = uuid4()
    input_ref = app.state.artifacts.stage(
        pipeline[2][0],
        pipeline[3][0].project_id,
        io.BytesIO(b"retained input"),
        kind="input",
        attempt_id=grouped,
    )
    submitted = submit(http, prefix, result, "json", key="r24-retain-export")
    assert submitted.status_code == 202
    assert worker.tick().state == "succeeded"
    output = client.get(submitted.headers["Location"], headers=headers[0]).json()["output"]
    artifact = UUID(output["artifact"]["artifact_id"])
    with admin_engine.begin() as connection:
        # Age only this synthetic artifact in the owned disposable database.
        # Re-enable the immutable guard before exercising production GC.
        connection.execute(text("ALTER TABLE fea.artifacts DISABLE TRIGGER immutable_artifact"))
        connection.execute(
            text(
                "UPDATE fea.artifacts SET created_at=clock_timestamp()-interval '2 days' "
                "WHERE id=:id OR id=:input"
            ),
            {"id": artifact, "input": input_ref.artifact_id},
        )
        connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        connection.execute(text("ALTER TABLE fea.artifacts ENABLE TRIGGER immutable_artifact"))
        connection.execute(
            text("UPDATE fea.artifacts SET state='corrupt' WHERE id=:id"), {"id": artifact}
        )
        key = connection.scalar(
            text("SELECT storage_key FROM fea.artifacts WHERE id=:id"), {"id": artifact}
        )
        attempt = connection.scalar(
            text("SELECT attempt_id FROM fea.artifacts WHERE id=:id"), {"id": artifact}
        )
    path = app.state.artifacts.store._path(key)
    original = path.read_bytes()
    assert (
        app.state.artifacts.cleanup_unpublished_attempt(
            pipeline[2][0], pipeline[3][0].project_id, grouped
        )
        == ()
    )
    assert (
        app.state.artifacts.cleanup_unpublished_attempt(
            pipeline[2][0], pipeline[3][0].project_id, attempt
        )
        == ()
    )
    assert (
        client.delete(prefix + f"/results/{result.result_id}", headers=headers[0]).status_code
        == 204
    )
    scope = pipeline[3][0]
    for apply in (False, True):
        outcome = collect(
            admin_engine,
            app.state.settings.data_dir / "artifacts",
            scope.tenant_id,
            scope.project_id,
            apply=apply,
        )
        assert str(artifact) not in outcome["artifact_ids"]
        assert str(input_ref.artifact_id) not in outcome["artifact_ids"]
        assert (
            app.state.artifacts.verify_staged(
                pipeline[2][0], pipeline[3][0].project_id, input_ref.artifact_id
            ).checksum
            == input_ref.checksum
        )
        assert path.read_bytes() == original
    (completion_evidence("R24") / "gc-export-reference.json").write_text(
        json.dumps(
            dict(
                status="passed",
                source_tombstoned=True,
                export_state="corrupt",
                retained=True,
                old_unreferenced_input_retained=True,
                ordinary_cleanup_retains_inputs_and_job_outputs=True,
                artifact_id=str(artifact),
                bytes=len(original),
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
