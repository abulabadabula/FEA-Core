"""Actual J2-layer child and fenced-publisher captured-authority revocation."""
import json
import threading
from datetime import UTC,datetime
from uuid import UUID,uuid4
import pytest
from sqlalchemy import select,update
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.queue import AUTH_DENIAL
from fea_backend.infrastructure.db.mappings import JobRow,CredentialRow,MembershipRow,EventRow
from fea_backend.infrastructure.db.material_static import PostgresMaterialStaticPublisher
from tests.evidence import completion_evidence
from tests.integration.db.test_r18_limits import observe_process,runner,terminal,start_worker,join_worker
from tests.integration.db.test_r19_layers import scope
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http,direct_store as direct_store,jobs as jobs,pipeline as pipeline,registry as registry,
)
from tests.numerical.native3d.test_layered_qualification import document,settings,definition as sourced
from tests.reliability.workers.test_process import wait_dead
pytestmark=[pytest.mark.postgres,pytest.mark.windows_process]


def definition(segments=1,many=False):
    request=settings(targets=[0.0]*2000) if many else settings()
    return document(),sourced(request).model_dump(mode='json')


def admit(direct_http,pipeline,document,definition):
    client,headers,_,_=direct_http
    prefix,url=scope(direct_http,pipeline,document)
    response=client.post(url+'/material-static-review',headers=headers[0],json=dict(definition=definition,wall_time_seconds=60,memory_mib=512))
    assert response.status_code==200,response.text
    review=response.json();assert review['task'] and not review['issues'],review
    body=dict(task=review['task'],expected_review_hash=review['review_hash'])
    auth={**headers[0],'Idempotency-Key':'r19-revoke-'+uuid4().hex}
    response=client.post(url+'/material-static-jobs',headers=auth,json=body)
    assert response.status_code==202,response.text
    return prefix,url,response.json()['job']['job_id'],body,auth


def write_evidence(name,value):
    (completion_evidence('R19')/(name+'.json')).write_text(json.dumps(value,indent=2),encoding='utf-8')


@pytest.mark.parametrize('kind', ['credential', 'membership'])
@pytest.mark.parametrize('boundary', ['solving', 'publication_authorization'])
def test_active_layered_revocation(direct_http, pipeline, admin_engine, tmp_path, monkeypatch, kind, boundary):
    client, headers, _, _ = direct_http
    entered, release = threading.Event(), threading.Event()
    observations, _ = observe_process(monkeypatch, entered if boundary == 'solving' else None)
    document, settings = definition(40 if boundary == 'solving' else 1, many=boundary == 'solving')
    prefix, url, job_id, body, auth = admit(direct_http, pipeline, document, settings)
    with admin_engine.connect() as conn:
        identity = conn.scalar(select(JobRow.identity).where(JobRow.id == job_id))
    credential_id = UUID(identity['credential_id'])
    principal_id = UUID(identity['principal_id'])
    tenant = pipeline[3][0].tenant_id
    publisher = PostgresMaterialStaticPublisher(direct_http[2].queue)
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
        for suffix in ['', '/path', '/layers']:
            endpoint = prefix + f'/material-static-jobs/{job_id}' + suffix
            response = client.get(endpoint, headers=headers[0]) if not suffix else client.post(endpoint, headers=headers[0], json={'step':0,'element_id':'shell'} if suffix=='/layers' else {})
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
    retry = client.post(url + '/material-static-jobs', headers=auth, json=body)
    assert retry.status_code == 202 and retry.json()['job'] == status['job']
    write_evidence(f'revocation-{kind}-{boundary}', dict(kind=kind, boundary=boundary,
        state=state, error_code=status['job']['error_code'], publisher_denials=denials,
        authorization_revoked_event='AUTHORIZATION_REVOKED' in codes,
        measurements=observations[0].model_dump(mode='json'), no_published_result=True, reserved_ms=0))

