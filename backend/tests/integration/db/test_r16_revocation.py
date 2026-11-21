"""P-Delta captured-identity revocation and real publisher ownership fences."""

import json
import threading
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update

from fea_backend.errors import BackendError
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import ArtifactRow, CredentialRow, EventRow, JobRow, MembershipRow
from fea_backend.infrastructure.db.pdelta import PostgresPDeltaPublisher
from fea_backend.infrastructure.db.queue import AUTH_DENIAL
from tests.evidence import completion_evidence
from tests.integration.db.test_r16_limits import observe_process, runner, scope, submit, terminal
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.numerical.native3d.test_advanced3d import column
from tests.reliability.workers.test_process import wait_dead

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def start_worker(worker):
    values, errors = [], []
    def work():
        try: values.append(worker.tick())
        except BaseException as error: errors.append(error)
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread, values, errors


def join_worker(thread, worker):
    thread.join(timeout=45)
    if thread.is_alive():
        worker.shutdown.set(); thread.join(timeout=10)
    assert not thread.is_alive(), 'Worker did not stop'


def write_evidence(name, value):
    (completion_evidence('R16') / (name + '.json')).write_text(json.dumps(value, indent=2), encoding='utf-8')


@pytest.mark.parametrize('kind', ['credential', 'membership'])
@pytest.mark.parametrize('boundary', ['solving', 'publication_authorization'])
def test_active_pdelta_revocation(direct_http, pipeline, admin_engine, tmp_path, monkeypatch, kind, boundary):
    client, headers, _, _ = direct_http
    entered, release = threading.Event(), threading.Event()
    observations, _ = observe_process(monkeypatch, entered if boundary == 'solving' else None)
    prefix, url = scope(direct_http, pipeline, column(80 if boundary == 'solving' else 2, 15000))
    job_id, body, auth = submit(direct_http, url, load_steps=100 if boundary == 'solving' else 4)
    with admin_engine.connect() as conn:
        identity = conn.scalar(select(JobRow.identity).where(JobRow.id == job_id))
    credential_id = UUID(identity['credential_id'])
    principal_id = UUID(identity['principal_id'])
    tenant = pipeline[3][0].tenant_id
    publisher = PostgresPDeltaPublisher(direct_http[2].queue)
    denials = []

    class AuthorizationGate:
        def publish(self, token, check, artifact, output, receipt):
            def authorized(value):
                entered.set()
                assert release.wait(15), 'Revocation did not release authorization check'
                try: return check(value)
                except BackendError as error:
                    denials.append(error.code)
                    raise
            return publisher.publish(token, authorized, artifact, output, receipt)

    worker = runner(direct_http, tmp_path, AuthorizationGate() if boundary != 'solving' else None)
    thread, values, errors = start_worker(worker)
    revoked = False
    try:
        assert entered.wait(40), 'Native solving/publication authorization boundary not reached'
        with admin_engine.begin() as conn:
            if kind == 'credential':
                conn.execute(update(CredentialRow).where(CredentialRow.id == credential_id).values(revoked_at=datetime.now(UTC)))
            else:
                conn.execute(update(MembershipRow).where(MembershipRow.tenant_id == tenant,
                    MembershipRow.user_id == principal_id).values(active=False))
        revoked = True
        for suffix in ['', '/responses', '/deformation']:
            endpoint = prefix + f'/pdelta-jobs/{job_id}' + suffix
            response = client.get(endpoint, headers=headers[0]) if not suffix else client.post(endpoint, headers=headers[0], json={'case_id': 'case:1'})
            assert response.status_code in {401, 403, 404}, response.text
        release.set()
        join_worker(thread, worker)
        assert not errors and values, errors
        with admin_engine.connect() as conn:
            state = conn.scalar(select(JobRow.state).where(JobRow.id == job_id))
            codes = list(conn.scalars(select(EventRow.code).where(EventRow.job_id == job_id)))
        if boundary == 'solving':
            assert state == 'cancelled' and 'AUTHORIZATION_REVOKED' in codes
            assert observations[0].error_code == 'CANCELLED'
        else:
            assert state in {'cancelled', 'failed'}
            assert len(denials) == 1 and denials[0] in AUTH_DENIAL
            assert observations[0].error_code is None
        assert len(observations) == 1
        wait_dead(observations[0].pid)
    finally:
        release.set()
        join_worker(thread, worker)
        if revoked:
            with admin_engine.begin() as conn:
                if kind == 'credential':
                    conn.execute(update(CredentialRow).where(CredentialRow.id == credential_id).values(revoked_at=None))
                else:
                    conn.execute(update(MembershipRow).where(MembershipRow.tenant_id == tenant,
                        MembershipRow.user_id == principal_id).values(active=True))
    status = terminal(direct_http, admin_engine, prefix, job_id, state, staged=boundary != 'solving')
    # Restoring access does not revive a terminal attempt or admit a duplicate job.
    retry = client.post(url + '/pdelta-jobs', headers=auth, json=body)
    assert retry.status_code == 202 and retry.json()['job'] == status['job']
    write_evidence(f'revocation-{kind}-{boundary}', dict(kind=kind, boundary=boundary,
        state=state, error_code=status['job']['error_code'], publisher_denials=denials,
        authorization_revoked_event='AUTHORIZATION_REVOKED' in codes,
        measurements=observations[0].model_dump(mode='json'), no_published_result=True, reserved_ms=0))


def test_pdelta_forged_owner_and_committed_replay(direct_http, pipeline, admin_engine, tmp_path, monkeypatch):
    client, headers, _, app = direct_http
    observations, _ = observe_process(monkeypatch)
    prefix, url = scope(direct_http, pipeline, column(2, 15000))
    job_id, _, _ = submit(direct_http, url)
    publisher = PostgresPDeltaPublisher(direct_http[2].queue)
    captured, refused = {}, []

    def forged(token):
        return [token.model_copy(update={part: value}) for part, value in
            [('worker_id', uuid4()), ('attempt_id', uuid4()), ('fencing_token', token.fencing_token + 1)]]

    class OwnershipProbe:
        def publish(self, token, check, artifact, output, receipt):
            captured['args'] = (token, check, artifact, output, receipt)
            for wrong in forged(token):
                with pytest.raises(BackendError) as error:
                    publisher.publish(wrong, check, artifact, output, receipt)
                assert error.value.code == 'JOB_OWNERSHIP_LOST'
                refused.append(error.value.code)
            with admin_engine.connect() as conn:
                assert conn.scalar(select(JobRow.task_output).where(JobRow.id == job_id)) is None
                assert conn.scalar(select(ArtifactRow.state).where(ArtifactRow.id == artifact.artifact_id)) == 'staged'
            return publisher.publish(token, check, artifact, output, receipt)

    worker = runner(direct_http, tmp_path, OwnershipProbe())
    value = worker.tick()
    assert value is not None and value.job_id == job_id and value.state == 'succeeded'
    before = client.get(prefix + f'/pdelta-jobs/{job_id}', headers=headers[0]).json()
    token, check, artifact, output, receipt = captured['args']
    assert publisher.publish(*captured['args']).state == 'succeeded'
    for wrong in forged(token):
        with pytest.raises(BackendError) as error:
            publisher.publish(wrong, check, artifact, output, receipt)
        assert error.value.code == 'JOB_OWNERSHIP_LOST'
        refused.append(error.value.code)
    after = client.get(prefix + f'/pdelta-jobs/{job_id}', headers=headers[0]).json()
    assert after == before
    wait_dead(observations[0].pid)
    with admin_engine.connect() as conn:
        assert len(list(conn.scalars(select(ArtifactRow.id).where(ArtifactRow.job_id == job_id, ArtifactRow.state == 'published')))) == 1
        assert inventory(conn, app.state.artifacts.store.store_id, code='BACKUP_INVALID').jobs >= 1
    write_evidence('forged-owner', dict(refused_before_and_after_commit=refused,
        exact_owner_replay_idempotent=True, no_replay_charge=True, published_artifacts=1))


def test_expired_pdelta_owner_cannot_publish(direct_http, pipeline, admin_engine, tmp_path, monkeypatch):
    client, _, _, _ = direct_http
    observations, _ = observe_process(monkeypatch)
    prefix, url = scope(direct_http, pipeline, column(2, 15000))
    job_id, body, auth = submit(direct_http, url, wall=12)
    publisher = PostgresPDeltaPublisher(direct_http[2].queue)
    stale_codes = []

    class ExpiryProbe:
        def publish(self, *args):
            with admin_engine.connect() as conn:
                from fea_backend.infrastructure.db.mappings import AttemptRow
                deadline = conn.scalar(select(AttemptRow.deadline_at).where(AttemptRow.job_id == job_id))
                remaining = (deadline - conn.scalar(select(func.clock_timestamp()))).total_seconds()
            assert remaining < 15
            threading.Event().wait(max(0, remaining) + 0.15)
            assert worker.queue.reap() == (job_id,)
            with pytest.raises(BackendError) as error:
                publisher.publish(*args)
            assert error.value.code == 'JOB_OWNERSHIP_LOST'
            stale_codes.append(error.value.code)
            raise error.value

    worker = runner(direct_http, tmp_path, ExpiryProbe())
    assert worker.tick() is None
    status = terminal(direct_http, admin_engine, prefix, job_id, 'failed', staged=True, attempt_state='expired')
    assert status['job']['error_code'] == 'WALL_TIME_LIMIT' and stale_codes == ['JOB_OWNERSHIP_LOST']
    assert worker.queue.reap() == ()
    retry = client.post(url + '/pdelta-jobs', headers=auth, json=body)
    assert retry.status_code == 202 and retry.json()['job'] == status['job']
    assert observations[0].error_code is None
    wait_dead(observations[0].pid)
    write_evidence('expired-owner', dict(stale_publisher_denials=stale_codes,
        job_error='WALL_TIME_LIMIT', attempt_state='expired', no_published_result=True, reserved_ms=0))
