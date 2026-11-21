"""Real reserved dependency waiting, one-time binding and native spectrum publication."""

from threading import Event
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.spectrum_queries import SpectrumPeakQuery
from fea_backend.domain.spectrum_waiting import SpectrumWaitingSubmission
from fea_backend.errors import BackendError
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import JobRow, MembershipRow
from fea_backend.infrastructure.db.spectrum import PostgresSpectrumPublisher
from fea_backend.sdk import FEAClient, SDKError
from fea_backend.workers.runner.spectrum_task import SpectrumRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import network as network
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry
from tests.integration.db.test_r11_modal import submit
from tests.numerical.native3d.test_spectrum_quality import spectrum

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def test_deferred_spectrum_real_parent_queue_and_sdk(
    http,
    pipeline,
    jobs,
    network,
    admin_engine,
    tmp_path,
):
    client, headers, worker, app = http
    prefix, _, plan, parent_job = submit(http, pipeline)
    project = pipeline[3][0].project_id
    parent_id = UUID(parent_job["job_id"])
    worker.spectrum_runner = SpectrumRunner(
        jobs[1],
        app.state.jobs,
        app.state.artifacts,
        ModalQueries(app.state.results, app.state.artifacts),
        PostgresSpectrumPublisher(jobs[1]),
        tmp_path / "spectrum-worker",
        Event(),
    )
    with FEAClient(
        str(network[0].base_url).rstrip("/"), headers[0]["Authorization"].removeprefix("Bearer ")
    ) as sdk:
        body = SpectrumWaitingSubmission(
            expected_plan_hash=plan["plan_hash"],
            settings=spectrum(),
            wall_time_seconds=30,
            memory_mib=512,
        )
        url = prefix + f"/analysis-jobs/{parent_id}/spectrum-dependencies"
        wrong = body.model_copy(update={"expected_plan_hash": "sha256:" + "0" * 64})
        assert (
            client.post(
                url,
                headers={**headers[0], "Idempotency-Key": "wait-wrong-plan"},
                json=wrong.model_dump(mode="json"),
            ).status_code
            == 409
        )
        assert (
            client.post(
                url,
                headers={**headers[2], "Idempotency-Key": "wait-wrong-scope"},
                json=body.model_dump(mode="json"),
            ).status_code
            == 404
        )
        waiting = sdk.submit_waiting_spectrum(project, parent_id, body, "wait-native-0001")
        assert waiting.resolved is None and waiting.output is None
        assert waiting.job.state == "queued" and waiting.job.attempt_count == 0
        assert waiting.job.reserved_ms == 30000 and waiting.job.spent_ms == 0
        assert (
            sdk.submit_waiting_spectrum(project, parent_id, body, "wait-native-0001").job.job_id
            == waiting.job.job_id
        )
        with pytest.raises(SDKError):
            sdk.spectrum_status(project, waiting.job.job_id)
        cancelled = sdk.submit_waiting_spectrum(project, parent_id, body, "wait-cancel-0001")
        assert (
            client.post(
                prefix + f"/analysis-jobs/{cancelled.job.job_id}/cancel", headers=headers[0]
            ).status_code
            == 200
        )
        assert sdk.spectrum_dependency_status(project, cancelled.job.job_id).job.reserved_ms == 0
        # A queue-role write cannot invent a result or mutate a frozen dependency.
        with pytest.raises(BackendError), jobs[1].transaction() as session:
            session.execute(
                update(JobRow)
                .where(JobRow.id == waiting.job.job_id)
                .values(dependency_payload={"version": "forged"})
            )
        with pytest.raises(BackendError), jobs[1].transaction() as session:
            session.execute(
                update(JobRow)
                .where(JobRow.id == waiting.job.job_id)
                .values(task_payload={"version": "fea-spectrum-task/1"}, source_result_id=uuid4())
            )
        lease = jobs[1].claim(worker.worker_id, app.state.jobs.check_execution)
        assert lease.job.job_id == parent_id
        # Four concurrency slots and ample memory are available: only the dependency blocks claim.
        assert jobs[1].claim(uuid4(), app.state.jobs.check_execution) is None
        parent = worker._attempt(lease)
        assert isinstance(parent, PublishedModalResult), parent
        # The parent is protected even before the waiting request binds its result ID.
        denied = client.delete(prefix + f"/results/{parent.result_id}", headers=headers[0])
        assert denied.status_code == 422 and denied.json()["code"] == "DB_CONSTRAINT_VIOLATION"
        assert sdk.spectrum_dependency_status(project, waiting.job.job_id).resolved is None
        outcome = worker.tick()
        assert outcome.state == "succeeded", outcome
        done = sdk.spectrum_dependency_status(project, waiting.job.job_id)
        assert done.resolved and done.output and done.resolved.source_result_id == parent.result_id
        assert done.resolved.source_raw_checksum == parent.raw_artifact.checksum
        assert (
            sdk.submit_waiting_spectrum(project, parent_id, body, "wait-native-0001").job.job_id
            == done.job.job_id
        )
        rows = sdk.spectrum_peaks(project, done.job.job_id, SpectrumPeakQuery(limit=100)).rows
        fy = next(
            r.peak
            for r in rows
            if r.channel.field == "support_resultant" and r.channel.component == "FY"
        )
        assert fy == pytest.approx(2000, rel=1e-10)
        with pytest.raises(BackendError):
            jobs[1].bind_spectrum(lease.token, done.resolved)
        # Both failed and cancelled parents settle their deferred consumer without a spectrum solve.
        for failure in ("cancel", "fail"):
            _, _, next_plan, next_parent = submit(http, pipeline, kind="wait-" + failure)
            next_id = UUID(next_parent["job_id"])
            next_body = body.model_copy(update={"expected_plan_hash": next_plan["plan_hash"]})
            child = sdk.submit_waiting_spectrum(
                project, next_id, next_body, "wait-parent-" + failure
            )
            if failure == "cancel":
                assert (
                    client.post(
                        prefix + f"/analysis-jobs/{next_id}/cancel", headers=headers[0]
                    ).status_code
                    == 200
                )
            else:
                failed_lease = jobs[1].claim(worker.worker_id, app.state.jobs.check_execution)
                assert failed_lease.job.job_id == next_id
                jobs[1].fail(failed_lease.token, "WALL_TIME_LIMIT")
            failed = worker.tick()
            assert failed.job_id == child.job.job_id and failed.state == "failed"
            assert failed.error_code == "SPECTRUM_DEPENDENCY_FAILED" and failed.reserved_ms == 0
            assert sdk.spectrum_dependency_status(project, child.job.job_id).resolved is None
        revoked = sdk.submit_waiting_spectrum(project, parent_id, body, "wait-revoked-0001")
        with admin_engine.begin() as conn:
            conn.execute(
                update(MembershipRow)
                .where(
                    MembershipRow.tenant_id == pipeline[3][0].tenant_id,
                    MembershipRow.user_id == pipeline[3][0].principal_id,
                )
                .values(active=False)
            )
        assert worker.tick() is None
        with admin_engine.connect() as conn:
            row = conn.execute(
                select(
                    JobRow.state, JobRow.attempt_count, JobRow.reserved_ms, JobRow.task_payload
                ).where(JobRow.id == revoked.job.job_id)
            ).one()
            assert row == ("cancelled", 0, 0, None)
            refs = inventory(conn, app.state.artifacts.store.store_id, code="BACKUP_INVALID")
        with pytest.raises(SDKError):
            sdk.spectrum_dependency_status(project, done.job.job_id)
        evidence = completion_evidence("R14")
        (evidence / "waiting-completed.json").write_text(
            done.model_dump_json(indent=2), encoding="utf-8"
        )
        (evidence / "references.json").write_text(refs.model_dump_json(indent=2), encoding="utf-8")
