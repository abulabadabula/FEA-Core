"""Real PG/RLS, isolated native solve, shared queue, child writer and private download."""

import csv
import hashlib
import io
import json
import threading
from threading import Event
from uuid import UUID

import pytest
from sqlalchemy import select, text, update

from fea_backend.domain.contracts import ResultField
from fea_backend.domain.exports import StaticExchange
from fea_backend.domain.jobs import AnalysisJob
from fea_backend.domain.queries import ResultQuery
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.exports import PostgresExportPublisher
from fea_backend.infrastructure.db.mappings import ArtifactRow, JobRow, MembershipRow
from fea_backend.workers.runner.exports import ExportRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import completed as completed
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import registry as registry

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def configure(http, jobs):
    _, _, worker, app = http
    worker.export_runner = ExportRunner(
        jobs[1],
        app.state.jobs,
        app.state.artifacts,
        app.state.result_queries,
        PostgresExportPublisher(jobs[1]),
        worker.directory,
        Event(),
    )
    return worker


def submit(http, prefix, result, format, *, key="r21-export-001", query=None):
    return http[0].post(
        prefix + f"/results/{result.result_id}/exports",
        headers={**http[1][0], "Idempotency-Key": key},
        json={"format": format, "query": query or {"field": "member_force", "limit": 2}},
    )


def decoded(data, format):
    if format == "json":
        StaticExchange.model_validate_json(data)
        document = json.loads(data)
        return document["metadata"], [ResultField.model_validate(r) for r in document["rows"]]
    records = list(csv.DictReader(io.StringIO(data.decode(), newline="")))
    chunks = [
        json.loads(row["metadata_json"]) for row in records if row["record_type"] == "metadata"
    ]
    assert [c["part"] for c in chunks] == list(range(chunks[0]["parts"]))
    return json.loads("".join(c["text"] for c in chunks)), [
        ResultField.model_validate({key: json.loads(row[key]) for key in ResultField.model_fields})
        for row in records
        if row["record_type"] == "field"
    ]


def test_export_exact_pages_download_and_duplicate(
    http, jobs, completed, pipeline, admin_engine, monkeypatch
):
    client, headers, _, app = http
    prefix, _, result = completed
    worker = configure(http, jobs)
    receipts = []
    query = ResultQuery(field="member_force", limit=2)
    expected, cursor = [], None
    while True:
        page = app.state.result_queries.query(
            app.state.identity_provider.authenticate(headers[0]["Authorization"][7:]),
            pipeline[3][0].project_id,
            result.result_id,
            query.model_copy(update={"cursor": cursor}),
        )
        expected.extend(page.rows)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert len(expected) > query.limit
    for format in ("csv", "json"):
        response = submit(http, prefix, result, format, key="r21-exact-" + format)
        assert response.status_code == 202, response.text
        job_id = response.json()["job"]["job_id"]
        duplicate = submit(http, prefix, result, format, key="r21-exact-" + format)
        assert duplicate.json()["job"]["job_id"] == job_id
        conflict = submit(
            http, prefix, result, "json" if format == "csv" else "csv", key="r21-exact-" + format
        )
        assert conflict.status_code == 409, conflict.text
        if format == "json":
            # Force a real committed heartbeat between replay lookup and publication lock.
            publisher = worker.export_runner.publisher
            actual_publish, actual_live = publisher.publish, jobs[1].live
            injected = []

            def raced_publish(
                token,
                check,
                artifact,
                output,
                injected=injected,
                actual_live=actual_live,
                actual_publish=actual_publish,
            ):
                def raced_live(session, current, **kwargs):
                    if not injected and threading.current_thread() is threading.main_thread():
                        injected.append(True)
                        jobs[1].heartbeat(current, check, phase="solving")
                    return actual_live(session, current, **kwargs)

                with monkeypatch.context() as patch:
                    patch.setattr(jobs[1], "live", raced_live)
                    first = actual_publish(token, check, artifact, output)
                    replay = actual_publish(token, check, artifact, output)
                    assert replay == first
                    with pytest.raises(BackendError) as stale:
                        actual_publish(
                            token.model_copy(update={"fencing_token": token.fencing_token + 1}),
                            check,
                            artifact,
                            output,
                        )
                    assert stale.value.code == "JOB_OWNERSHIP_LOST"
                    return replay

            with monkeypatch.context() as patch:
                patch.setattr(publisher, "publish", raced_publish)
                outcome = worker.tick()
            assert injected == [True]
        else:
            outcome = worker.tick()
        assert isinstance(outcome, AnalysisJob) and outcome.state == "succeeded", outcome
        status = client.get(response.headers["Location"], headers=headers[0])
        assert status.status_code == 200, status.text
        value = status.json()
        reference = value["output"]["artifact"]
        path = prefix + f"/artifacts/{reference['artifact_id']}/download"
        data = client.get(path, headers=headers[0])
        assert data.status_code == 200, data.text
        assert "sha256:" + hashlib.sha256(data.content).hexdigest() == reference["checksum"]
        metadata, actual = decoded(data.content, format)
        assert actual == expected
        assert metadata["source_manifest_checksum"] == result.manifest_artifact.checksum
        assert metadata["source_overview"]["provenance"] == app.state.result_queries.summary(
            app.state.identity_provider.authenticate(headers[0]["Authorization"][7:]),
            pipeline[3][0].project_id,
            result.result_id,
        ).provenance.model_dump(mode="json")
        assert metadata["analysis_kind"] == "linear_static"
        assert metadata["source_overview"]["quality_report"]["design_code_checked"] is False
        assert (
            client.get(path, headers={**headers[0], "Range": "bytes=1-70"}).content
            == data.content[1:71]
        )
        assert (
            client.get(path, headers={**headers[0], "Range": "bytes=999999999-"}).status_code == 416
        )
        for index in (1, 2):
            other = path.replace(str(pipeline[3][0].project_id), str(pipeline[3][index].project_id))
            assert client.get(other, headers=headers[index]).status_code == 404
        assert client.get(path).status_code == 401
        receipts.append(
            {
                "format": format,
                "job_id": job_id,
                "output": value["output"],
                "exact_component_error": 0,
                "pages": (len(actual) + 1) // 2,
            }
        )
    directory = completion_evidence("R21")
    (directory / ("beam-exchange-" + receipts[0]["job_id"] + ".json")).write_text(
        json.dumps(receipts, indent=2) + "\n", encoding="utf-8"
    )
    # Tampering is detected before any successful download headers.
    artifact_id = UUID(reference["artifact_id"])
    with admin_engine.connect() as connection:
        row = connection.execute(
            select(ArtifactRow.storage_key).where(ArtifactRow.id == artifact_id)
        ).scalar_one()
    store = app.state.artifacts.store
    path_on_disk = store.root / row
    path_on_disk.write_bytes(b"tampered")
    corrupt = client.get(path, headers=headers[0])
    assert corrupt.status_code == 503 and corrupt.json()["code"] == "ARTIFACT_CORRUPT"
    # A derived export cannot outlive the source result's authorization/tombstone.
    assert (
        client.delete(prefix + f"/results/{result.result_id}", headers=headers[0]).status_code
        == 204
    )
    csv_artifact = receipts[0]["output"]["artifact"]["artifact_id"]
    assert (
        client.get(prefix + f"/artifacts/{csv_artifact}/download", headers=headers[0]).status_code
        == 404
    )
    assert (
        client.get(prefix + f"/export-jobs/{receipts[0]['job_id']}", headers=headers[0]).status_code
        == 404
    )


def test_cancel_queued_running_and_revocation(http, jobs, completed, pipeline, admin_engine):
    client, headers, _, app = http
    prefix, _, result = completed
    worker = configure(http, jobs)
    queued = submit(http, prefix, result, "json", key="r21-queued-cancel")
    assert queued.status_code == 202, queued.text
    job_id = queued.json()["job"]["job_id"]
    cancelled = client.post(prefix + f"/analysis-jobs/{job_id}/cancel", headers=headers[0])
    assert cancelled.json()["state"] == "cancelled"
    assert worker.tick() is None
    running = submit(http, prefix, result, "csv", key="r21-running-cancel")
    assert running.status_code == 202, running.text
    lease = jobs[1].claim(worker.worker_id, app.state.jobs.check_execution)
    assert lease is not None
    client.post(prefix + f"/analysis-jobs/{lease.job.job_id}/cancel", headers=headers[0])
    assert worker._attempt(lease).state == "cancelled"
    revoked = submit(http, prefix, result, "json", key="r21-auth-revoked")
    assert revoked.status_code == 202, revoked.text
    scope = pipeline[3][0]
    with admin_engine.begin() as connection:
        connection.execute(
            update(MembershipRow)
            .where(
                MembershipRow.tenant_id == scope.tenant_id,
                MembershipRow.user_id == scope.principal_id,
            )
            .values(active=False)
        )
    assert worker.tick() is None
    assert client.get(revoked.headers["Location"], headers=headers[0]).status_code in {401, 404}
    with admin_engine.connect() as connection:
        row = connection.execute(
            select(JobRow.state, JobRow.error_code, JobRow.reserved_ms).where(
                JobRow.id == UUID(revoked.json()["job"]["job_id"])
            )
        ).one()
    assert tuple(row) == ("cancelled", "AUTHORIZATION_REVOKED", 0)


def test_file_partial_and_database_publication_rollback(
    http, jobs, completed, admin_engine, monkeypatch
):
    client, headers, _, app = http
    prefix, _, result = completed
    worker = configure(http, jobs)
    store = app.state.artifacts.store
    actual_put = store.put_new

    class Interrupted:
        def __init__(self, source):
            self.source, self.calls = source, 0

        def read(self, size):
            self.calls += 1
            if self.calls > 1:
                raise OSError("R21 injected interrupted disk write")
            return self.source.read(min(size, 128))

    failed_file = submit(http, prefix, result, "csv", key="r21-partial-disk")
    assert failed_file.status_code == 202, failed_file.text
    with monkeypatch.context() as patch:
        patch.setattr(store, "put_new", lambda key, source: actual_put(key, Interrupted(source)))
        outcome = worker.tick()
    assert outcome.state == "failed" and outcome.error_code == "ARTIFACT_STORAGE_FAILURE"
    with admin_engine.connect() as connection:
        row = connection.execute(
            select(ArtifactRow.state, ArtifactRow.storage_key).where(
                ArtifactRow.job_id == outcome.job_id
            )
        ).one()
    assert row.state == "failed" and not (store.root / row.storage_key).exists()
    assert not list(store.root.rglob(".upload-*"))
    failed_db = submit(http, prefix, result, "json", key="r21-partial-db")
    assert failed_db.status_code == 202, failed_db.text
    with admin_engine.begin() as connection:
        connection.execute(
            text("""CREATE FUNCTION fea.r21_injected_failure() RETURNS trigger
            LANGUAGE plpgsql AS $$ BEGIN
            IF NEW.kind='result_export' AND NEW.state='published' THEN
              RAISE EXCEPTION 'R21 injected DB publication failure' USING ERRCODE='23514';
            END IF; RETURN NEW; END $$""")
        )
        connection.execute(
            text("""CREATE TRIGGER z_r21_fault BEFORE UPDATE ON fea.artifacts
            FOR EACH ROW EXECUTE FUNCTION fea.r21_injected_failure()""")
        )
    try:
        outcome = worker.tick()
    finally:
        with admin_engine.begin() as connection:
            connection.execute(text("DROP TRIGGER z_r21_fault ON fea.artifacts"))
            connection.execute(text("DROP FUNCTION fea.r21_injected_failure()"))
    assert outcome.state == "failed" and outcome.error_code == "DB_CONSTRAINT_VIOLATION"
    status = client.get(failed_db.headers["Location"], headers=headers[0]).json()
    assert status["output"] is None and status["job"]["reserved_ms"] == 0
    with admin_engine.connect() as connection:
        artifact_id, state = connection.execute(
            select(ArtifactRow.id, ArtifactRow.state).where(ArtifactRow.job_id == outcome.job_id)
        ).one()
    assert state == "staged"
    assert (
        client.get(prefix + f"/artifacts/{artifact_id}/download", headers=headers[0]).status_code
        == 404
    )
    # Actual staged bytes survive for existing orphan cleanup; no partial public receipt.
    (completion_evidence("R21") / ("failures-" + str(outcome.job_id) + ".json")).write_text(
        json.dumps(
            {
                "file_failure": "ARTIFACT_STORAGE_FAILURE",
                "db_failure": outcome.model_dump(mode="json"),
                "artifact_state": state,
                "public_download_status": 404,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    # A cancellation committed after bytes are verified still wins publication.
    cancelled = submit(http, prefix, result, "json", key="r21-cancel-at-publish")
    assert cancelled.status_code == 202, cancelled.text
    publisher = worker.export_runner.publisher
    actual_publish = publisher.publish

    def cancel_before_publish(token, check, artifact, output):
        response = client.post(prefix + f"/analysis-jobs/{token.job_id}/cancel", headers=headers[0])
        assert response.json()["state"] == "cancel_requested"
        return actual_publish(token, check, artifact, output)

    with monkeypatch.context() as patch:
        patch.setattr(publisher, "publish", cancel_before_publish)
        outcome = worker.tick()
    assert outcome.state == "cancelled"
    status = client.get(cancelled.headers["Location"], headers=headers[0]).json()
    assert status["output"] is None
