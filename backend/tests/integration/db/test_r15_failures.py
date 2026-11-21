"""Real history child cancellation/budgets and file/SQL failure before publication."""
import json
import threading
from uuid import uuid4
import pytest
from sqlalchemy import func,select,text

from fea_backend.domain.history_task import HistorySubmission
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import JobRow,ArtifactRow,AttemptRow
from tests.evidence import completion_evidence
from tests.integration.db.test_r15_history import parent
from tests.integration.db.test_r11_modal import (
    http as http,jobs as jobs,modal_store as modal_store,pipeline as pipeline,registry as registry,
)
from tests.integration.db.test_r16_limits import observe_process
from tests.integration.db.test_r18_limits import start_worker,join_worker
from tests.numerical.native3d.test_history_qualification import settings
from tests.reliability.workers.test_process import wait_dead

pytestmark=[pytest.mark.postgres,pytest.mark.windows_process]


def admit(http,pipeline,tmp_path,request=None,wall=60):
    prefix,result,query=parent(http,pipeline,tmp_path,request)
    client,headers,_,_=http;base=prefix+f'/results/{result.result_id}'
    review=client.post(base+'/history-review',headers=headers[0],json=query.model_dump(mode='json'))
    assert review.status_code==200,review.text
    body=HistorySubmission(query=query,expected_review_hash=review.json()['review_hash'],wall_time_seconds=wall,memory_mib=512).model_dump(mode='json')
    auth={**headers[0],'Idempotency-Key':'r15-failure-'+uuid4().hex}
    response=client.post(base+'/history-jobs',headers=auth,json=body)
    assert response.status_code==202,response.text
    return prefix,base,response.json()['job']['job_id'],body,auth


def terminal(http,admin_engine,prefix,job,state,attempt_state=None):
    client,headers,_,app=http
    response=client.get(prefix+'/history-jobs/'+job,headers=headers[0]);assert response.status_code==200,response.text
    status=response.json();assert status['job']['state']==state and status['output'] is None,status
    assert status['job']['reserved_ms']==0 and status['job']['attempt_count']==1
    with admin_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(ArtifactRow).where(ArtifactRow.job_id==job,ArtifactRow.state=='published'))==0
        attempts=list(conn.execute(select(AttemptRow.state,AttemptRow.finished_at).where(AttemptRow.job_id==job)))
        assert len(attempts)==1 and attempts[0].state==(attempt_state or state) and attempts[0].finished_at is not None
        inventory(conn,app.state.artifacts.store.store_id,code='BACKUP_INVALID')
    return status


@pytest.mark.parametrize('failure',['wall','output','file','database','cancel_solving'])
def test_history_real_failures_never_publish_incomplete_success(http,pipeline,admin_engine,tmp_path,monkeypatch,failure):
    request=settings()
    if failure in {'output','cancel_solving'}:
        value=request.model_dump(mode='json');value['grid'].update(steps=50000 if failure=='output' else 30000,excitations=[])
        from fea_backend.domain.inelastic3d import ModalHistorySettings
        request=ModalHistorySettings.model_validate(value)
    prefix,base,job,body,auth=admit(http,pipeline,tmp_path,request,wall=3 if failure=='wall' else 60)
    client,headers,worker,app=http
    entered=threading.Event();observations,limits=observe_process(monkeypatch,entered if failure=='cancel_solving' else None)
    if failure=='file':
        store=app.state.artifacts.store;original=store.put_new
        def obstructed(key,source):
            path=store._path(key,create=True);path.mkdir()
            try:return original(key,source)
            finally:path.rmdir()
        monkeypatch.setattr(store,'put_new',obstructed)
    if failure=='database':
        with admin_engine.begin() as conn:
            conn.execute(text("""CREATE FUNCTION fea.r15_reject_success() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN RAISE EXCEPTION 'R15 publication fault probe' USING ERRCODE='40001'; END $$"""))
            conn.execute(text("""CREATE TRIGGER r15_reject_history_success BEFORE UPDATE ON fea.analysis_jobs
                FOR EACH ROW WHEN(NEW.kind='modal_history' AND NEW.state='succeeded') EXECUTE FUNCTION fea.r15_reject_success()"""))
    try:
        if failure=='cancel_solving':
            thread,values,errors=start_worker(worker)
            try:
                assert entered.wait(40),'History child solving phase not observed'
                response=client.post(prefix+f'/analysis-jobs/{job}/cancel',headers=headers[0])
                assert response.status_code==200 and response.json()['state']=='cancel_requested',response.text
            finally:join_worker(thread,worker)
            assert not errors and values,errors
            result=values[0]
        else:result=worker.tick()
    finally:
        if failure=='database':
            with admin_engine.begin() as conn:
                conn.execute(text('DROP TRIGGER r15_reject_history_success ON fea.analysis_jobs'))
                conn.execute(text('DROP FUNCTION fea.r15_reject_success()'))
    reaped=result is None
    if reaped:
        assert failure=='wall'
        assert [str(v) for v in worker.queue.reap()]==[job]
    status=terminal(http,admin_engine,prefix,job,'cancelled' if failure=='cancel_solving' else 'failed',attempt_state='expired' if reaped else None)
    codes=dict(wall={'WALL_TIME_LIMIT'},output={'HISTORY_RESOURCE_LIMIT'},
        file={'ARTIFACT_ALREADY_EXISTS','ARTIFACT_STORAGE_FAILURE'},database={'DB_RETRY_REQUIRED'},cancel_solving={'CANCELLED'})
    assert status['job']['error_code'] in codes[failure],status
    if observations:
        assert len(observations)==1
        wait_dead(observations[0].pid)
    else:
        # Dependency verification/loading is part of the same wall budget. A
        # deadline already exhausted there must refuse before creating a child.
        assert failure=='wall' and status['source']['wall_time_seconds']==3
        with admin_engine.connect() as conn:
            deadline,finished=conn.execute(select(AttemptRow.deadline_at,AttemptRow.finished_at).where(AttemptRow.job_id==job)).one()
            assert finished>=deadline
    retry=client.post(base+'/history-jobs',headers=auth,json=body)
    assert retry.status_code==202 and retry.json()['job']==status['job']
    (completion_evidence('R15')/(failure+'.json')).write_text(json.dumps(dict(status=status,
        process=observations[0].model_dump(mode='json') if observations else None,
        limits=limits[0].model_dump(mode='json') if limits else None,
        no_published_result=True,reaper_recovery=reaped),indent=2),encoding='utf-8')
