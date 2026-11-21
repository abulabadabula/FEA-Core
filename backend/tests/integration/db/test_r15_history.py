"""Real modal parent -> history child -> indexed, authorized SDK/HTTP slices."""
import json
from uuid import uuid4
import pytest
from sqlalchemy import func,select

from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.history_task import HistoryDependencyQuery,HistorySubmission,HistorySliceQuery
from fea_backend.domain.modal import ModalReferenceQuery
from fea_backend.domain.serialization import contract_hash
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.history import PostgresHistoryPublisher
from fea_backend.infrastructure.db.mappings import ArtifactRow,JobRow
from fea_backend.sdk import FEAClient
from fea_backend.workers.runner.history_task import HistoryRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r11_modal import (
    http as http,jobs as jobs,modal_store as modal_store,pipeline as pipeline,registry as registry,submit,
)
from tests.numerical.native3d.test_history_qualification import settings,scalar_reference

pytestmark=[pytest.mark.postgres,pytest.mark.windows_process]


def parent(http,pipeline,tmp_path,request=None):
    client,headers,worker,app=http
    prefix,_,payload,_=submit(http,pipeline)
    result=worker.tick();assert isinstance(result,PublishedModalResult),result
    frozen=AnalysisPlan.model_validate(payload).execution.modal
    query=HistoryDependencyQuery(settings=request or settings(),modal=ModalReferenceQuery(
        revision_id=result.revision_id,input=frozen.analysis,input_hash=contract_hash(frozen),
        mass_hash=frozen.mass_hash,dependency_hash=frozen.modal_dependency_hash,compiled_hash=frozen.compiled_hash,
        mesh_hash=None,implementation_hash=frozen.runtime_source_hash))
    worker.history_runner=HistoryRunner(worker.queue,app.state.jobs,app.state.artifacts,
        ModalQueries(app.state.results,app.state.artifacts),PostgresHistoryPublisher(worker.queue),tmp_path/'history-work',worker.shutdown)
    return prefix,result,query


@pytest.mark.parametrize('stride',[1,7])
def test_actual_history_worker_indexed_sdk_and_exact_boundary_reads(http,pipeline,admin_engine,tmp_path,stride):
    request=settings(stride);prefix,modal,query=parent(http,pipeline,tmp_path,request)
    client,headers,worker,app=http;project=pipeline[3][0].project_id
    token=headers[0]['Authorization'].removeprefix('Bearer ');key='r15-'+uuid4().hex
    with FEAClient('http://127.0.0.1',token,transport=client._transport) as sdk:
        review=sdk.review_history(project,modal.result_id,query)
        submission=HistorySubmission(query=query,expected_review_hash=review.review_hash,wall_time_seconds=60,memory_mib=512)
        admitted=sdk.submit_history(project,modal.result_id,submission,key)
        assert sdk.submit_history(project,modal.result_id,submission,key).job.job_id==admitted.job.job_id
        result=worker.tick();assert result is not None and result.job_id==admitted.job.job_id
        status=sdk.history_status(project,admitted.job.job_id)
        assert status.job.state=='succeeded' and status.output is not None,status
        assert status.output.measurements.isolation=='windows-job-object/1'
        assert status.output.index is not None and len(status.output.index.blocks)>4
        metadata=sdk.history_metadata(project,status.job.job_id)
        assert metadata.support_basis=='retained_modal_restoring_force'
        expected=scalar_reference(request)
        channel=next(i for i,c in enumerate(metadata.channels) if (c.entity_id,c.field,c.component)==('node:j','nodal_displacement','UY'))
        tip=metadata.dof_keys.index(('node:j','UY'))
        endpoint=prefix+'/history-jobs/'+str(status.job.job_id)
        pages=[]
        for field,index,column in [('signed_responses',channel,0),('relative_accelerations',tip,2),('absolute_accelerations',tip,3)]:
            first=0;steps=[]
            while True:
                payload=HistorySliceQuery(field=field,entity_indices=(index,),first_time_index=first,limit=128)
                page=sdk.history_samples(project,status.job.job_id,payload);pages.append(page.model_dump(mode='json'))
                assert page.chunk is not None
                for sample in page.chunk.samples:
                    steps.append(sample.time_index)
                    assert sample.time_s==sample.time_index*request.grid.dt
                    assert sample.values[0]==pytest.approx(expected[sample.time_index,column],rel=1e-9,abs=1e-11)
                if page.next_time_index is None:break
                first=page.next_time_index
            assert steps==sorted(set(range(0,261,stride))|{260})
            boundary=HistorySliceQuery(field=field,entity_indices=(index,),first_time_index=127,last_time_index=135,limit=4)
            page=sdk.history_samples(project,status.job.job_id,boundary)
            response=client.post(endpoint+'/samples',headers=headers[0],json=boundary.model_dump(mode='json'))
            assert response.status_code==200 and response.json()==page.model_dump(mode='json')
        assert metadata.minima[channel]==pytest.approx(float(expected[:,0].min()),abs=1e-12)
        assert metadata.minimum_internal_steps[channel]==int(expected[:,0].argmin())
        assert status.job.reserved_ms==0 and status.job.attempt_count==1
        assert client.get(endpoint,headers=headers[2]).status_code==404
        if stride==1:
            with admin_engine.connect() as conn:key_path=conn.scalar(select(ArtifactRow.storage_key).where(ArtifactRow.id==status.output.artifact.artifact_id))
            target=app.state.artifacts.store.root/key_path;original=target.read_bytes()
            window=next(b for b in status.output.index.blocks if b.field=='signed_responses')
            changed=bytearray(original);changed[window.offset+window.length//2]^=1
            try:
                target.write_bytes(changed)
                corrupt=client.post(endpoint+'/samples',headers=headers[0],json=dict(field='signed_responses',entity_indices=[channel],limit=1))
                assert corrupt.status_code==503 and corrupt.json()['code']=='ARTIFACT_CORRUPT',corrupt.text
            finally:target.write_bytes(original)
        with admin_engine.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id==project,JobRow.kind=='modal_history'))==1
            assert conn.scalar(select(func.count()).select_from(ArtifactRow).where(ArtifactRow.job_id==status.job.job_id,ArtifactRow.state=='published'))==1
            inventory(conn,app.state.artifacts.store.store_id,code='BACKUP_INVALID')
        (completion_evidence('R15')/f'worker-{stride}.json').write_text(json.dumps(dict(
            status=status.model_dump(mode='json'),metadata=metadata.model_dump(mode='json'),pages=pages,
            exact_sdk_http=True,corrupt_read_refused=stride==1),indent=2),encoding='utf-8')


def test_history_review_refuses_out_of_record_resource_and_modal_mismatch(http,pipeline,admin_engine,tmp_path):
    prefix,modal,query=parent(http,pipeline,tmp_path)
    client,headers,_,_=http;endpoint=prefix+f'/results/{modal.result_id}/history-review';refusals=[]
    for fault in ['time_range','resource','modal_mismatch']:
        value=query.model_dump(mode='json')
        if fault=='time_range':value['settings']['grid']['excitations'][0]['extrapolation']='reject'
        if fault=='resource':value['settings']['grid'].update(steps=50001,excitations=[])
        if fault=='modal_mismatch':value['settings']['mass']['nodal'][0]['mass_kg']=2000
        response=client.post(endpoint,headers=headers[0],json=value)
        assert 400<=response.status_code<500,response.text
        refusals.append(dict(fault=fault,status=response.status_code,body=response.json()))
    with admin_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id==pipeline[3][0].project_id,JobRow.kind=='modal_history'))==0
    (completion_evidence('R15')/'review-refusals.json').write_text(json.dumps(refusals,indent=2),encoding='utf-8')
