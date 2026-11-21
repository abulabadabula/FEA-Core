"""Real direct-history child/publication cancellation and fail-closed budgets."""

import json
import threading
from uuid import UUID, uuid4
from datetime import UTC, datetime
import pytest
from sqlalchemy import func, select, update

from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.queue import AUTH_DENIAL
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import ArtifactRow, AttemptRow, JobRow, CredentialRow, MembershipRow, EventRow
from fea_backend.infrastructure.db.direct_history import PostgresDirectPublisher
from fea_backend.workers.runner.direct_history_task import DirectRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r16_limits import scope, observe_process
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.numerical.native3d.test_advanced3d import column
from tests.reliability.workers.test_process import wait_dead

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def definition(segments=1,many=False):
    from tests.numerical.native3d.test_direct_qualification import settings,definition as sourced
    document=column(segments,axial=0,lateral=1)
    value=settings().model_dump(mode='json')
    value['constitutive']['hinges'][0]['element_id']='e0'
    value['mass']['nodal'][0]['node_id']=f'n{segments}'
    if many:value['grid'].update(steps=2000,output_stride=20,excitations=[])
    from fea_backend.domain.inelastic3d import DirectHistorySettings
    return document,sourced(DirectHistorySettings.model_validate(value)).model_dump(mode='json')


def admit(direct_http,pipeline,document,settings,wall=60,memory=512):
    client,headers,_,_ = direct_http
    prefix,url = scope(direct_http,pipeline,document)
    response = client.post(url+'/direct-history-review',headers=headers[0],json=dict(definition=settings,wall_time_seconds=wall,memory_mib=memory))
    assert response.status_code == 200,response.text
    review = response.json(); assert review['task'] and not review['issues'],review
    body = dict(task=review['task'],expected_review_hash=review['review_hash'])
    auth = {**headers[0],'Idempotency-Key':'r20-limit-'+uuid4().hex}
    response = client.post(url+'/direct-history-jobs',headers=auth,json=body)
    assert response.status_code == 202,response.text
    return prefix,url,response.json()['job']['job_id'],body,auth


def runner(direct_http,tmp_path,publisher=None):
    _,_,worker,app = direct_http
    worker.direct_runner = DirectRunner(worker.queue,app.state.jobs,app.state.artifacts,
        publisher or PostgresDirectPublisher(worker.queue),tmp_path/'material-work',worker.shutdown)
    return worker


def terminal(direct_http,admin_engine,prefix,job,state,attempt_state=None,staged=False):
    client,headers,_,app = direct_http
    response = client.get(prefix+'/direct-history-jobs/'+job,headers=headers[0]); assert response.status_code == 200,response.text
    status = response.json(); assert status['job']['state'] == state,status
    assert status['output'] is None and status.get('diagnostic') is None
    assert status['job']['reserved_ms'] == 0 and status['job']['attempt_count'] == 1
    with admin_engine.connect() as conn:
        attempts = list(conn.execute(select(AttemptRow.state,AttemptRow.finished_at).where(AttemptRow.job_id == job)))
        assert len(attempts) == 1 and attempts[0].state == (attempt_state or state) and attempts[0].finished_at is not None
        artifacts = list(conn.scalars(select(ArtifactRow.state).where(ArtifactRow.job_id == job)))
        assert 'published' not in artifacts
        if staged: assert artifacts and set(artifacts) == {'staged'}
        inventory(conn,app.state.artifacts.store.store_id,code='BACKUP_INVALID')
    return status


@pytest.mark.parametrize('boundary',['solving','publication'])
def test_active_direct_cancellation(direct_http,pipeline,admin_engine,tmp_path,monkeypatch,boundary):
    entered,release = threading.Event(),threading.Event()
    measurements,_ = observe_process(monkeypatch,entered if boundary == 'solving' else None)
    document,settings = definition(40 if boundary == 'solving' else 1,many=boundary == 'solving')
    prefix,url,job,body,auth = admit(direct_http,pipeline,document,settings)
    publisher = PostgresDirectPublisher(direct_http[2].queue)
    class PublicationGate:
        def publish(self,*args):
            entered.set(); assert release.wait(15),'Cancellation did not release publication gate'
            return publisher.publish(*args)
    worker = runner(direct_http,tmp_path,PublicationGate() if boundary == 'publication' else None)
    results,errors = [],[]
    def work():
        try: results.append(worker.tick())
        except BaseException as error: errors.append(error)
    thread = threading.Thread(target=work,daemon=True);thread.start()
    client,headers,_,_ = direct_http
    try:
        assert entered.wait(40),'Native child/publication boundary not reached'
        response = client.post(prefix+f'/analysis-jobs/{job}/cancel',headers=headers[0])
        assert response.status_code == 200 and response.json()['state'] == 'cancel_requested',response.text
    finally:
        release.set();thread.join(timeout=45)
        if thread.is_alive(): worker.shutdown.set();thread.join(timeout=10)
    assert not thread.is_alive() and not errors,errors
    assert results and results[0] is not None and str(results[0].job_id) == job
    status = terminal(direct_http,admin_engine,prefix,job,'cancelled',staged=boundary == 'publication')
    assert status['job']['error_code'] == 'CANCELLED'
    assert len(measurements) == 1 and measurements[0].error_code == ('CANCELLED' if boundary == 'solving' else None)
    wait_dead(measurements[0].pid)
    retry = client.post(url+'/direct-history-jobs',headers=auth,json=body)
    assert retry.status_code == 202 and retry.json()['job'] == status['job']
    (completion_evidence('R20')/('cancel-'+boundary+'.json')).write_text(json.dumps(dict(boundary=boundary,
        status=status,measurements=measurements[0].model_dump(mode='json')),indent=2),encoding='utf-8')


@pytest.mark.parametrize('limit',['wall','memory','cpu'])
def test_actual_direct_resource_failure(direct_http,pipeline,admin_engine,tmp_path,monkeypatch,limit):
    measurements,configured = observe_process(monkeypatch)
    if limit=='cpu':
        from fea_backend.workers.runner import advanced
        observed=advanced.run_process
        def strict_cpu(argv,directory,limits,cancel):
            return observed(argv,directory,limits.model_copy(update={'cpu_seconds':.4}),cancel)
        monkeypatch.setattr(advanced,'run_process',strict_cpu)
    document,settings = definition()
    prefix,url,job,body,auth = admit(direct_http,pipeline,document,settings,wall=3 if limit == 'wall' else 60,memory=32 if limit == 'memory' else 512)
    worker = runner(direct_http,tmp_path);result = worker.tick()
    reaped = result is None
    if reaped:
        assert limit == 'wall'
        assert [str(value) for value in worker.queue.reap()] == [job] and worker.queue.reap() == ()
    else: assert str(result.job_id) == job
    status = terminal(direct_http,admin_engine,prefix,job,'failed',attempt_state='expired' if reaped else None)
    assert status['job']['error_code'] in ({'WALL_TIME_LIMIT'} if limit == 'wall' else {'CPU_TIME_LIMIT'} if limit=='cpu' else {'OUT_OF_MEMORY','PROCESS_CRASH'}),status
    assert len(measurements) == len(configured) == 1
    if limit == 'wall': assert measurements[0].error_code == 'WALL_TIME_LIMIT' and configured[0].wall_seconds <= 3
    elif limit=='cpu': assert configured[0].cpu_seconds==.4 and measurements[0].error_code=='CPU_TIME_LIMIT'
    else: assert configured[0].memory_mib == 32
    wait_dead(measurements[0].pid)
    retry = direct_http[0].post(url+'/direct-history-jobs',headers=auth,json=body)
    assert retry.status_code == 202 and retry.json()['job'] == status['job']
    (completion_evidence('R20')/('limit-'+limit+'.json')).write_text(json.dumps(dict(status=status,reaper_recovery=reaped,
        configured=configured[0].model_dump(mode='json'),measurements=measurements[0].model_dump(mode='json')),indent=2),encoding='utf-8')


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
    (completion_evidence('R20') / (name + '.json')).write_text(json.dumps(value, indent=2), encoding='utf-8')


def test_direct_internal_output_budget_fails_without_success(direct_http,pipeline,admin_engine,tmp_path):
    document,value=definition(40,many=True)
    value['settings']['grid']['steps']=3000
    prefix,url,job,body,auth=admit(direct_http,pipeline,document,value)
    result=runner(direct_http,tmp_path).tick()
    assert result is not None and str(result.job_id)==job
    status=terminal(direct_http,admin_engine,prefix,job,'failed')
    assert status['job']['error_code']=='HISTORY_RESOURCE_LIMIT',status
    write_evidence('internal-output-budget',dict(status=status,no_published_result=True))


@pytest.mark.parametrize('steps',[50001,4000])
def test_direct_step_or_iteration_budget_refused_before_admission(direct_http,pipeline,admin_engine,steps):
    document,value=definition()
    prefix,url=scope(direct_http,pipeline,document)
    value['settings']['grid'].update(steps=steps,excitations=[])
    client,headers,_,_=direct_http
    response=client.post(url+'/direct-history-review',headers=headers[0],json=dict(definition=value,wall_time_seconds=60,memory_mib=512))
    assert response.status_code==422,response.text
    with admin_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id==pipeline[3][0].project_id))==0
    write_evidence('step-budget-'+str(steps),dict(http_status=response.status_code,body=response.json(),no_job=True))


@pytest.mark.parametrize('kind', ['credential', 'membership'])
@pytest.mark.parametrize('boundary', ['solving', 'publication_authorization'])
def test_active_direct_revocation(direct_http, pipeline, admin_engine, tmp_path, monkeypatch, kind, boundary):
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
    publisher = PostgresDirectPublisher(direct_http[2].queue)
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
        for suffix in ['', '/channel', '/motion']:
            endpoint = prefix + f'/direct-history-jobs/{job_id}' + suffix
            response = client.get(endpoint, headers=headers[0]) if not suffix else client.post(endpoint, headers=headers[0], json=dict(node_id='n1',dof='UY',field='displacements') if suffix=='/channel' else {})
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
    retry = client.post(url + '/direct-history-jobs', headers=auth, json=body)
    assert retry.status_code == 202 and retry.json()['job'] == status['job']
    write_evidence(f'revocation-{kind}-{boundary}', dict(kind=kind, boundary=boundary,
        state=state, error_code=status['job']['error_code'], publisher_denials=denials,
        authorization_revoked_event='AUTHORIZATION_REVOKED' in codes,
        measurements=observations[0].model_dump(mode='json'), no_published_result=True, reserved_ms=0))

