"""Real spectrum attempt boundaries; computed receipts never become false success."""

import json
import threading
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update

from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.modal import ModalReferenceQuery
from fea_backend.domain.serialization import contract_hash
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery
from fea_backend.domain.spectrum_queries import SpectrumSubmission
from fea_backend.errors import BackendError
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import (
    ArtifactRow,
    AttemptRow,
    CredentialRow,
    JobRow,
    MembershipRow,
)
from fea_backend.infrastructure.db.queue import AUTH_DENIAL
from fea_backend.infrastructure.db.spectrum import PostgresSpectrumPublisher
from fea_backend.workers.runner.spectrum_task import SpectrumRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r11_modal import (
    http as http,
)
from tests.integration.db.test_r11_modal import (
    jobs as jobs,
)
from tests.integration.db.test_r11_modal import (
    modal_store as modal_store,
)
from tests.integration.db.test_r11_modal import (
    pipeline as pipeline,
)
from tests.integration.db.test_r11_modal import (
    registry as registry,
)
from tests.integration.db.test_r11_modal import (
    submit,
)
from tests.integration.db.test_r18_limits import join_worker, start_worker
from tests.numerical.native3d.test_spectrum_quality import spectrum
from tests.reliability.workers.test_process import wait_dead

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def parent(http, pipeline):
    client, headers, worker, _ = http
    prefix, _, payload, _ = submit(http, pipeline)
    result = worker.tick()
    assert isinstance(result, PublishedModalResult), result
    frozen = AnalysisPlan.model_validate(payload).execution.modal
    query = SpectrumDependencyQuery(
        settings=spectrum(),
        modal=ModalReferenceQuery(
            revision_id=result.revision_id,
            input=frozen.analysis,
            input_hash=contract_hash(frozen),
            mass_hash=frozen.mass_hash,
            dependency_hash=frozen.modal_dependency_hash,
            compiled_hash=frozen.compiled_hash,
            mesh_hash=None,
            implementation_hash=frozen.runtime_source_hash,
        ),
    )
    return prefix, prefix + f"/results/{result.result_id}", query


def admit(http, pipeline, *, wall=60, memory=512, heavy=False):
    prefix, base, query = parent(http, pipeline)
    client, headers, _, _ = http
    if heavy:
        # Explicit constant synthetic records make the real child observable;
        # no sleeps or replacement numerical implementation are introduced.
        points = [[i / 100, 1.0] for i in range(10000)]
        query = query.model_copy(
            update={
                "settings": spectrum(
                    excitations=[
                        dict(
                            direction=d,
                            scale_m_s2=2.0,
                            extrapolation="reject",
                            function=dict(
                                id="S:" + d, kind="response_spectrum", damping=0.05, points=points
                            ),
                        )
                        for d in ["UX", "UY", "UZ"]
                    ]
                )
            }
        )
    response = client.post(
        base + "/spectrum-dependency", headers=headers[0], json=query.model_dump(mode="json")
    )
    assert response.status_code == 200, response.text
    body = SpectrumSubmission(
        query=query,
        expected_review_hash=response.json()["identity_hash"],
        wall_time_seconds=wall,
        memory_mib=memory,
    ).model_dump(mode="json")
    auth = {**headers[0], "Idempotency-Key": uuid4().hex}
    response = client.post(base + "/spectrum-jobs", headers=auth, json=body)
    assert response.status_code == 202, response.text
    return prefix, base, response.json()["job"]["job_id"], body, auth


def runner(http, tmp_path, publisher=None):
    _, _, worker, app = http
    worker.spectrum_runner = SpectrumRunner(
        worker.queue,
        app.state.jobs,
        app.state.artifacts,
        ModalQueries(app.state.results, app.state.artifacts),
        publisher or PostgresSpectrumPublisher(worker.queue),
        tmp_path / "spectrum",
        worker.shutdown,
    )
    return worker


def observe(monkeypatch, entered=None, release=None):
    from fea_backend.workers.runner import spectrum as execution

    original = execution.run_process
    measured, limits, phases = [], [], []

    def run(argv, directory, configured, cancel):
        limits.append(configured)

        def tick():
            progress = directory / "progress.jsonl"
            if progress.exists():
                lines = progress.read_text(encoding="utf-8").splitlines()
                if lines:
                    phase = json.loads(lines[-1])["phase"]
                    if phase not in phases:
                        phases.append(phase)
                    if phase == "validating" and entered is not None and not entered.is_set():
                        entered.set()
                        assert release.wait(15), "Attempt boundary was not released"

        result = original(argv, directory, configured, cancel, tick=tick)
        measured.append(result)
        return result

    monkeypatch.setattr(execution, "run_process", run)
    return measured, limits, phases


def terminal(http, admin_engine, prefix, job_id):
    client, headers, _, app = http
    with admin_engine.connect() as conn:
        row = conn.execute(
            select(
                JobRow.state, JobRow.reserved_ms, JobRow.task_output, JobRow.attempt_count
            ).where(JobRow.id == job_id)
        ).one()
        assert row.state in {"cancelled", "failed"} and row.reserved_ms == 0
        assert row.task_output is None and row.attempt_count == 1
        assert (
            conn.scalar(
                select(func.count())
                .select_from(ArtifactRow)
                .where(ArtifactRow.job_id == job_id, ArtifactRow.state == "published")
            )
            == 0
        )
        attempt = conn.execute(
            select(AttemptRow.finished_at, AttemptRow.deadline_at, AttemptRow.state).where(
                AttemptRow.job_id == job_id
            )
        ).one()
        assert attempt.finished_at is not None and attempt.state in {
            "failed",
            "cancelled",
            "expired",
        }
        inventory(conn, app.state.artifacts.store.store_id, code="BACKUP_INVALID")
    response = client.get(prefix + "/spectrum-jobs/" + job_id, headers=headers[0])
    assert response.status_code == 200 and response.json()["output"] is None, response.text
    return response.json(), attempt


@pytest.mark.parametrize("boundary", ["child", "publication"])
@pytest.mark.parametrize("action", ["cancel", "credential", "membership"])
def test_spectrum_active_cancellation_and_revocation(
    http, pipeline, admin_engine, tmp_path, monkeypatch, action, boundary
):
    prefix, base, job_id, body, auth = admit(http, pipeline, heavy=boundary == "child")
    client, headers, _, _ = http
    entered, release = threading.Event(), threading.Event()
    measured, _, phases = observe(monkeypatch, entered if boundary == "child" else None, release)
    publisher = PostgresSpectrumPublisher(http[2].queue)
    denied = []

    class PublicationGate:
        def publish(self, token, check, artifact, output, verified):
            def checked(value):
                entered.set()
                assert release.wait(15), "Publication authorization was not released"
                try:
                    return check(value)
                except BackendError as error:
                    denied.append(error.code)
                    raise

            if action == "cancel":
                entered.set()
                assert release.wait(15), "Publication cancellation was not released"
            return publisher.publish(
                token, check if action == "cancel" else checked, artifact, output, verified
            )

    worker = runner(http, tmp_path, PublicationGate() if boundary == "publication" else None)
    with admin_engine.connect() as conn:
        identity = conn.scalar(select(JobRow.identity).where(JobRow.id == job_id))
    credential, principal, tenant = (
        UUID(identity["credential_id"]),
        UUID(identity["principal_id"]),
        pipeline[3][0].tenant_id,
    )
    thread, values, errors = start_worker(worker)
    changed = False
    try:
        assert entered.wait(40), "Actual spectrum child/publication boundary not observed"
        if action == "cancel":
            response = client.post(prefix + f"/analysis-jobs/{job_id}/cancel", headers=headers[0])
            assert response.status_code == 200 and response.json()["state"] == "cancel_requested"
        else:
            with admin_engine.begin() as conn:
                if action == "credential":
                    conn.execute(
                        update(CredentialRow)
                        .where(CredentialRow.id == credential)
                        .values(revoked_at=datetime.now(UTC))
                    )
                else:
                    conn.execute(
                        update(MembershipRow)
                        .where(
                            MembershipRow.tenant_id == tenant, MembershipRow.user_id == principal
                        )
                        .values(active=False)
                    )
            changed = True
            assert client.get(
                prefix + "/spectrum-jobs/" + job_id, headers=headers[0]
            ).status_code in {401, 403, 404}
        release.set()
        join_worker(thread, worker)
        assert not errors and values, errors
        if action != "cancel" and boundary == "publication":
            assert len(denied) == 1 and denied[0] in AUTH_DENIAL, denied
        if measured:
            assert len(measured) == 1
            wait_dead(measured[0].pid)
    finally:
        release.set()
        join_worker(thread, worker)
        if changed:
            with admin_engine.begin() as conn:
                if action == "credential":
                    conn.execute(
                        update(CredentialRow)
                        .where(CredentialRow.id == credential)
                        .values(revoked_at=None)
                    )
                else:
                    conn.execute(
                        update(MembershipRow)
                        .where(
                            MembershipRow.tenant_id == tenant, MembershipRow.user_id == principal
                        )
                        .values(active=True)
                    )
    status, _ = terminal(http, admin_engine, prefix, job_id)
    if action == "cancel":
        assert status["job"]["state"] == "cancelled" and status["job"]["error_code"] == "CANCELLED"
        retry = client.post(base + "/spectrum-jobs", headers=auth, json=body)
        assert retry.status_code == 202 and retry.json()["job"] == status["job"]
    (completion_evidence("R14") / f"{action}-{boundary}.json").write_text(
        json.dumps(
            dict(
                status=status,
                phases=phases,
                denied=denied,
                measurements=[m.model_dump(mode="json") for m in measured],
                no_published_result=True,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("limit", ["wall", "memory"])
def test_spectrum_real_resource_refusal(http, pipeline, admin_engine, tmp_path, monkeypatch, limit):
    prefix, _, job_id, _, _ = admit(
        http,
        pipeline,
        wall=3 if limit == "wall" else 60,
        memory=32 if limit == "memory" else 512,
        heavy=True,
    )
    measured, limits, _ = observe(monkeypatch)
    worker = runner(http, tmp_path)
    result = worker.tick()
    if result is None:
        assert limit == "wall"
        assert [str(value) for value in worker.queue.reap()] == [job_id]
    status, attempt = terminal(http, admin_engine, prefix, job_id)
    assert status["job"]["error_code"] in (
        {"WALL_TIME_LIMIT"} if limit == "wall" else {"OUT_OF_MEMORY", "PROCESS_CRASH"}
    )
    if measured:
        assert len(measured) == len(limits) == 1
        wait_dead(measured[0].pid)
    if limit == "wall":
        assert all(v.wall_seconds <= 3 for v in limits)
        if not measured or measured[0].error_code is None:
            assert attempt.finished_at >= attempt.deadline_at
    else:
        assert measured and limits[0].memory_mib == 32
    (completion_evidence("R14") / f"limit-{limit}.json").write_text(
        json.dumps(
            dict(
                status=status,
                measurements=[m.model_dump(mode="json") for m in measured],
                limits=[v.model_dump(mode="json") for v in limits],
                deadline=str(attempt.deadline_at),
                finished=str(attempt.finished_at),
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


def test_spectrum_rejects_changed_modal_references_before_job(http, pipeline, admin_engine):
    prefix, base, query = parent(http, pipeline)
    client, headers, _, _ = http
    refused = []
    for field, value in [
        ("revision_id", str(uuid4())),
        ("mass_hash", "sha256:" + "0" * 64),
        ("mesh_hash", "sha256:" + "1" * 64),
        ("implementation_hash", "sha256:" + "2" * 64),
    ]:
        changed = query.model_dump(mode="json")
        changed["modal"][field] = value
        response = client.post(base + "/spectrum-dependency", headers=headers[0], json=changed)
        assert 400 <= response.status_code < 500, response.text
        refused.append(dict(field=field, http_status=response.status_code, error=response.json()))
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(JobRow)
                .where(
                    JobRow.project_id == pipeline[3][0].project_id,
                    JobRow.kind == "response_spectrum",
                )
            )
            == 0
        )
    (completion_evidence("R14") / "reference-refusals.json").write_text(
        json.dumps(refused, indent=2), encoding="utf-8"
    )
