"""Real unilateral child/publication cancellation and fail-closed budgets."""

import json
import threading
from uuid import uuid4
import pytest
from sqlalchemy import func, select

from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import ArtifactRow, AttemptRow, JobRow
from fea_backend.infrastructure.db.unilateral import PostgresAxialPublisher
from fea_backend.workers.runner.unilateral_task import AxialRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r16_limits import scope, observe_process
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.numerical.native3d.test_advanced3d import column
from tests.reliability.workers.test_process import wait_dead

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def definition(segments=1, many=False):
    document = column(segments, axial=10, lateral=0)
    document['supports'] += [dict(node_id=f'n{i}', fixed_dofs=['UY','UZ','RX','RY','RZ']) for i in range(1,segments+1)]
    cases = ['case:1']
    if many:
        document['load_combinations'] = [dict(id=f'combination:{i}', kind='linear_add', cases=[dict(case_id='case:1',factor=1.0)]) for i in range(31)]
        cases += [f'combination:{i}' for i in range(31)]
    settings = dict(id='axial', idealization='axial_only_from_eb_geometry/1',
        assignments=[dict(element_id=e['id'],behavior='bilateral') for e in document['elements']],case_ids=cases,
        member_load_policy='reject_member_loads_and_active_self_weight',mass_policy='not_used_in_static_axial_analysis',geometric_policy='fixed_geometry_no_pdelta')
    return document,settings


def admit(direct_http,pipeline,document,settings,wall=60,memory=512):
    client,headers,_,_ = direct_http
    prefix,url = scope(direct_http,pipeline,document,settings['case_ids'])
    response = client.post(url+'/axial-review',headers=headers[0],json=dict(settings=settings,wall_time_seconds=wall,memory_mib=memory))
    assert response.status_code == 200,response.text
    review = response.json(); assert review['task'] and not review['issues'],review
    body = dict(task=review['task'],expected_review_hash=review['review_hash'])
    auth = {**headers[0],'Idempotency-Key':'r17-limit-'+uuid4().hex}
    response = client.post(url+'/axial-jobs',headers=auth,json=body)
    assert response.status_code == 202,response.text
    return prefix,url,response.json()['job']['job_id'],body,auth


def runner(direct_http,tmp_path,publisher=None):
    _,_,worker,app = direct_http
    worker.axial_runner = AxialRunner(worker.queue,app.state.jobs,app.state.artifacts,
        publisher or PostgresAxialPublisher(worker.queue),tmp_path/'axial-work',worker.shutdown)
    return worker


def terminal(direct_http,admin_engine,prefix,job,state,attempt_state=None,staged=False):
    client,headers,_,app = direct_http
    response = client.get(prefix+'/axial-jobs/'+job,headers=headers[0]); assert response.status_code == 200,response.text
    status = response.json(); assert status['job']['state'] == state,status
    assert status['output'] is None and status['diagnostic'] is None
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
def test_active_axial_cancellation(direct_http,pipeline,admin_engine,tmp_path,monkeypatch,boundary):
    entered,release = threading.Event(),threading.Event()
    measurements,_ = observe_process(monkeypatch,entered if boundary == 'solving' else None)
    document,settings = definition(199 if boundary == 'solving' else 1,many=boundary == 'solving')
    prefix,url,job,body,auth = admit(direct_http,pipeline,document,settings)
    publisher = PostgresAxialPublisher(direct_http[2].queue)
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
    retry = client.post(url+'/axial-jobs',headers=auth,json=body)
    assert retry.status_code == 202 and retry.json()['job'] == status['job']
    (completion_evidence('R17')/('cancel-'+boundary+'.json')).write_text(json.dumps(dict(boundary=boundary,
        status=status,measurements=measurements[0].model_dump(mode='json')),indent=2),encoding='utf-8')


@pytest.mark.parametrize('limit',['wall','memory'])
def test_actual_axial_resource_failure(direct_http,pipeline,admin_engine,tmp_path,monkeypatch,limit):
    measurements,configured = observe_process(monkeypatch)
    document,settings = definition()
    prefix,url,job,body,auth = admit(direct_http,pipeline,document,settings,wall=3 if limit == 'wall' else 60,memory=32 if limit == 'memory' else 512)
    worker = runner(direct_http,tmp_path);result = worker.tick()
    reaped = result is None
    if reaped:
        assert limit == 'wall'
        assert [str(value) for value in worker.queue.reap()] == [job] and worker.queue.reap() == ()
    else: assert str(result.job_id) == job
    status = terminal(direct_http,admin_engine,prefix,job,'failed',attempt_state='expired' if reaped else None)
    assert status['job']['error_code'] in ({'WALL_TIME_LIMIT'} if limit == 'wall' else {'OUT_OF_MEMORY','PROCESS_CRASH'}),status
    assert len(measurements) == len(configured) == 1
    if limit == 'wall': assert measurements[0].error_code == 'WALL_TIME_LIMIT' and configured[0].wall_seconds <= 3
    else: assert configured[0].memory_mib == 32
    wait_dead(measurements[0].pid)
    retry = direct_http[0].post(url+'/axial-jobs',headers=auth,json=body)
    assert retry.status_code == 202 and retry.json()['job'] == status['job']
    (completion_evidence('R17')/('limit-'+limit+'.json')).write_text(json.dumps(dict(status=status,reaper_recovery=reaped,
        configured=configured[0].model_dump(mode='json'),measurements=measurements[0].model_dump(mode='json')),indent=2),encoding='utf-8')


def test_axial_review_refuses_301_free_translations(direct_http,pipeline,admin_engine):
    document,settings = definition(199)
    for support in document['supports'][1:103]: support['fixed_dofs'].remove('UY')
    client,headers,_,_ = direct_http
    prefix,url = scope(direct_http,pipeline,document,settings['case_ids'])
    response = client.post(url+'/axial-review',headers=headers[0],json=dict(settings=settings,wall_time_seconds=60,memory_mib=512))
    assert response.status_code == 200,response.text
    review = response.json();assert review['task'] is None and any(i['code']=='UNILATERAL_DOF_LIMIT' for i in review['issues']),review
    with admin_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id == pipeline[3][0].project_id)) == 0
    (completion_evidence('R17')/'limit-admission-dofs.json').write_text(json.dumps(review,indent=2),encoding='utf-8')
