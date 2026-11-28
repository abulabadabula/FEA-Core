"""Real scoped tombstones, maintenance exclusion and conservative file GC."""

import io
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from fea_backend.domain.artifacts import ArtifactRecord
from fea_backend.errors import BackendError
from fea_backend.infrastructure.backup.common import maintenance
from fea_backend.infrastructure.backup.gc import collect
from fea_backend.infrastructure.backup.snapshot import backup
from fea_backend.infrastructure.db.mappings import ArtifactRow, ResultSetRow
from tests.integration.db.test_http_jobs import completed as completed
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import plan_and_submit, save
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = pytest.mark.postgres


def reserve(http, pipeline, *, old=True):
    service = http[3].state.artifacts
    identity, project = pipeline[2][0], pipeline[3][0].project_id
    scope = service.authorization.require(identity, project, "analysis:submit")[1]
    record = ArtifactRecord(
        artifact_id=uuid4(),
        tenant_id=scope.tenant_id,
        project_id=project,
        created_by=scope.principal_id,
        kind="diagnostic",
        format="bin",
        media_type="application/octet-stream",
        state="uploading",
        created_at=datetime.now(UTC) - timedelta(days=2 if old else 0),
        store_id=service.store.store_id,
        storage_key=f"{scope.tenant_id.hex}/{project.hex}/{uuid4().hex}/{uuid4().hex}.bin",
    )
    with service.work(scope) as uow:
        uow.artifacts.reserve(record)
        uow.commit()
    return service, scope, record


@pytest.mark.windows_process
def test_result_tombstone_hides_summary_manifest_and_download_but_keeps_history(
    http, completed, admin_engine, pipeline
):
    client, headers, _, _ = http
    prefix, _, result = completed
    descriptor_query = {"job_id": [str(result.job_id), str(uuid4())]}
    expected = {
        "result_id": str(result.result_id),
        "job_id": str(result.job_id),
        "revision_id": str(result.revision_id),
        "plan_id": str(result.plan_id),
        "attempt_id": str(result.attempt_id),
        "analysis": "linear_static",
    }
    descriptor_path = "/analysis-result-descriptors"
    before = client.get(prefix + descriptor_path, params=descriptor_query, headers=headers[0])
    assert before.status_code == 200
    assert before.json() == [expected]
    for index in (1, 2):
        other = f"/api/v1/projects/{pipeline[3][index].project_id}"
        foreign = client.get(
            other + descriptor_path, params=descriptor_query, headers=headers[index]
        )
        assert foreign.status_code == 200
        assert foreign.json() == []
        assert (
            client.delete(
                other + f"/results/{result.result_id}", headers=headers[index]
            ).status_code
            == 404
        )
    assert (
        client.delete(prefix + f"/results/{result.result_id}", headers=headers[0]).status_code
        == 204
    )
    after = client.get(prefix + descriptor_path, params=descriptor_query, headers=headers[0])
    assert after.status_code == 200
    assert after.json() == []
    for path in (
        f"/analysis-jobs/{result.job_id}/result-descriptor",
        f"/results/{result.result_id}/summary",
        f"/results/{result.result_id}/manifest",
        f"/results/{result.result_id}/chunks",
        f"/results/{result.result_id}/chunks/0",
        f"/artifacts/{result.fields_artifact.artifact_id}/download",
        f"/artifacts/{result.raw_artifact.artifact_id}/download",
    ):
        assert client.get(prefix + path, headers=headers[0]).status_code == 404
    assert (
        client.post(
            prefix + f"/results/{result.result_id}/queries",
            headers=headers[0],
            json={"field": "nodal_translation"},
        ).status_code
        == 404
    )
    with admin_engine.connect() as conn:
        assert conn.scalar(
            select(ResultSetRow.payload).where(ResultSetRow.id == result.result_id)
        ) == result.model_dump(mode="json")
        assert (
            conn.scalar(
                text("SELECT state FROM fea.analysis_jobs WHERE id=:id"), dict(id=result.job_id)
            )
            == "succeeded"
        )


def test_scoped_gc_dry_run_age_and_exact_unpublished_file_delete(
    http, pipeline, admin_engine, tmp_path
):
    service, scope, record = reserve(http, pipeline)
    stored = service.store.put_new(record.storage_key, io.BytesIO(b"old unpublished object"))
    with service.work(scope) as uow:
        uow.artifacts.complete(record.artifact_id, stored)
        uow.commit()
    root = http[3].state.settings.data_dir / "artifacts"
    dry = collect(admin_engine, root, scope.tenant_id, scope.project_id)
    assert dry["artifact_ids"] == [str(record.artifact_id)]
    assert service.store.head(record.storage_key) == stored
    applied = collect(admin_engine, root, scope.tenant_id, scope.project_id, apply=True)
    assert applied["count"] == 1 and not service.store._path(record.storage_key).exists()
    assert collect(admin_engine, root, scope.tenant_id, scope.project_id, apply=True)["count"] == 0
    with pytest.raises(BackendError):
        collect(admin_engine, root, pipeline[3][2].tenant_id, scope.project_id, apply=True)
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(select(ArtifactRow.state).where(ArtifactRow.id == record.artifact_id))
            == "deleted"
        )
        assert (
            conn.scalar(
                text("SELECT count(*) FROM fea.maintenance_audit WHERE project_id=:id"),
                dict(id=scope.project_id),
            )
            >= 2
        )


def test_gc_does_not_delete_an_actual_old_inflight_upload(http, pipeline, admin_engine):
    service, scope, record = reserve(http, pipeline)
    entered, release = Event(), Event()

    class Slow(io.BytesIO):
        def read(self, size=-1):
            entered.set()
            assert release.wait(10)
            return super().read(size)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(service.store.put_new, record.storage_key, Slow(b"live upload"))
        try:
            assert entered.wait(5)
            result = collect(
                admin_engine,
                http[3].state.settings.data_dir / "artifacts",
                scope.tenant_id,
                scope.project_id,
                apply=True,
            )
            assert result["count"] == 0
        finally:
            release.set()
        content = future.result(timeout=10)
    assert service.store.head(record.storage_key) == content


def test_backup_refuses_upload_and_ordinary_roles_cannot_maintain(
    http, pipeline, admin_engine, app_engine, admin_url, tmp_path
):
    reserve(http, pipeline)
    with pytest.raises(BackendError) as error:
        backup(admin_engine, admin_url, http[3].state.settings, tmp_path / "backup")
    assert error.value.code == "MAINTENANCE_NOT_QUIESCENT" and not (tmp_path / "backup").exists()
    with pytest.raises(BackendError) as error:
        with maintenance(app_engine):
            pytest.fail("API role obtained global maintenance")
    assert error.value.code == "MAINTENANCE_OPERATOR_REQUIRED"


def test_maintenance_share_lock_blocks_writes_but_allows_reads(http, pipeline, admin_engine):
    with maintenance(admin_engine, require_quiet=False) as conn:
        assert conn.scalar(text("SELECT count(*) FROM fea.projects")) > 0
        with pytest.raises(BackendError) as busy:
            with maintenance(admin_engine, require_quiet=False):
                pytest.fail("Two operator maintenance windows overlap")
        assert busy.value.code == "MAINTENANCE_BUSY"
        with admin_engine.connect() as other:
            other.execute(text("SET LOCAL lock_timeout='100ms'"))
            with pytest.raises(DBAPIError):
                other.execute(
                    text("UPDATE fea.projects SET name=name WHERE id=:id"),
                    dict(id=pipeline[3][0].project_id),
                )


def test_deleted_project_rejects_submission_and_old_queue_owner(
    http, pipeline, cantilever, admin_engine
):
    client, headers, worker, _ = http
    prefix, revision = save(http, pipeline, cantilever)
    submitted, body = plan_and_submit(http, prefix, revision)
    assert client.delete(prefix, headers=headers[0]).status_code == 204
    assert (
        client.post(
            prefix + "/analysis-jobs",
            headers={**headers[0], "Idempotency-Key": "deleted-parent-new-job"},
            json=body,
        ).status_code
        == 404
    )
    assert worker.tick() is None
    with admin_engine.connect() as conn:
        job = conn.execute(
            text("SELECT state,reserved_ms FROM fea.analysis_jobs WHERE id=:id"),
            dict(id=submitted.json()["job_id"]),
        ).one()
        assert job[0] in {"failed", "cancelled"} and job[1] == 0
        assert (
            conn.scalar(
                text("SELECT count(*) FROM fea.result_sets WHERE job_id=:id"),
                dict(id=submitted.json()["job_id"]),
            )
            == 0
        )


@pytest.mark.windows_process
def test_project_delete_during_publication_prevents_late_worker_exposure(
    http, pipeline, cantilever, admin_engine, monkeypatch
):
    client, headers, worker, _ = http
    prefix, revision = save(http, pipeline, cantilever)
    submitted, _ = plan_and_submit(http, prefix, revision)
    original = worker.publisher.publish
    captured = []

    def delete_before_publish(*args, **kwargs):
        captured.append((args, kwargs))
        assert client.delete(prefix, headers=headers[0]).status_code == 204
        return original(*args, **kwargs)

    monkeypatch.setattr(worker.publisher, "publish", delete_before_publish)
    worker.tick()
    assert captured
    with pytest.raises(BackendError):
        original(*captured[0][0], **captured[0][1])
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM fea.result_sets WHERE job_id=:id"),
                dict(id=submitted.json()["job_id"]),
            )
            == 0
        )
        assert (
            conn.scalar(
                text("SELECT count(*) FROM fea.artifacts WHERE job_id=:id AND state='published'"),
                dict(id=submitted.json()["job_id"]),
            )
            == 0
        )
