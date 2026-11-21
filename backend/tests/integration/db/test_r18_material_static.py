"""Real material-static review/SDK/PG/Worker publication, exact reads and refusals."""

import json
from uuid import UUID, uuid4
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError

from fea_backend.domain.material_static import HingePathDefinition
from fea_backend.domain.material_static_task import MaterialStaticRequest, MaterialStaticSubmission, MaterialPathQuery, MaterialStateQuery
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import ArtifactRow, JobRow
from fea_backend.infrastructure.db.material_static import PostgresMaterialStaticPublisher
from fea_backend.sdk.client import FEAClient
from fea_backend.workers.runner.material_static_task import MaterialStaticRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r16_limits import scope
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.numerical.native3d.test_hinge_qualification import document, settings, hinge

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def definition(request):
    return HingePathDefinition(material_policy='fixed_geometry_bilinear_hinges',settings=request,
        hinge_sources=[dict(hinge_id=h.id,stiffness_basis='Explicit synthetic series spring k',
            yield_basis='Explicit synthetic yield moment My',hardening_basis='Explicit bilinear benchmark ratio') for h in request.constitutive.hinges])


@pytest.mark.parametrize('mode',['load','displacement','preload','nonconvergence','line_search'])
def test_actual_hinge_worker_sdk_and_exact_queries(direct_http,pipeline,admin_engine,tmp_path,mode):
    client,headers,worker,app = direct_http
    doc = document(preload=mode=='preload',ratio=10.0 if mode=='line_search' else 0)
    changes={}
    if mode in {'displacement','line_search'}:
        changes.update(control='displacement',control_node='node:j',control_dof='UY',targets=[0.001,0.01])
    if mode=='preload': changes.update(preload_case_id='case:gravity',preload_steps=2)
    if mode=='nonconvergence': changes.update(newton=dict(max_iterations=2))
    if mode=='line_search':
        changes.update(targets=[0.01],line_search_reductions=1,constitutive=dict(hinges=[hinge('RY'),hinge('RZ')]))
    request=settings(**changes)
    cases=('case:1','case:gravity') if mode=='preload' else ('case:1',)
    prefix,url = scope(direct_http,pipeline,doc,cases=cases)
    project=pipeline[3][0].project_id; plan=UUID(url.rsplit('/',1)[1])
    token=headers[0]['Authorization'].removeprefix('Bearer ')
    key='r18-'+uuid4().hex
    payload=MaterialStaticRequest(definition=definition(request),wall_time_seconds=60.0,memory_mib=512)
    with FEAClient('http://127.0.0.1',token,transport=client._transport) as sdk:
        reviewed=sdk.review_material_static(project,plan,payload)
        assert reviewed.task is not None and not reviewed.issues,reviewed
        submission=MaterialStaticSubmission(task=reviewed.task,expected_review_hash=reviewed.review_hash)
        admitted=sdk.submit_material_static(project,plan,submission,key); job=admitted.job.job_id
        worker.material_static_runner=MaterialStaticRunner(worker.queue,app.state.jobs,app.state.artifacts,
            PostgresMaterialStaticPublisher(worker.queue),tmp_path/'material-work',worker.shutdown)
        result=worker.tick();assert result is not None and result.job_id==job
        status=sdk.material_static_status(project,job)
        assert status.job.reserved_ms==0 and status.job.attempt_count==1
        endpoint=prefix+'/material-static-jobs/'+str(job)
        if mode in {'nonconvergence','line_search'}:
            expected_code='NONLINEAR_NONCONVERGENCE' if mode=='nonconvergence' else 'NONLINEAR_LINE_SEARCH'
            assert status.job.state=='failed' and status.job.error_code==expected_code,status
            assert status.output is None
            assert status.diagnostic is not None
            trace=status.diagnostic.report.diagnostic
            assert trace.case_id=='case:1' and trace.phase=='path' and trace.failed_step==0 and trace.last_committed_step==-1
            assert trace.failed_iteration==(1 if mode=='nonconvergence' else 0)
            assert trace.recorded_iterations==trace.failed_iteration+1
            assert trace.hinge_ids==tuple(h.id for h in request.constitutive.hinges)
            assert status.diagnostic.report.matches(status.source,expected_code)
            changed=status.diagnostic.model_dump(mode='json')
            changed['report']['diagnostic']['target']+=1
            with pytest.raises(DBAPIError),admin_engine.begin() as conn:
                conn.execute(update(JobRow).where(JobRow.id==job).values(task_diagnostic=changed))
            assert sdk.material_static_status(project,job)==status
        else:
            assert status.job.state=='succeeded' and status.output is not None,status
            assert status.diagnostic is None
            assert status.output.measurements.isolation=='windows-job-object/1'
            query=MaterialPathQuery(monitor_node='node:j',monitor_dof='UY',limit=2)
            rows=[];pages=[]
            while True:
                page=sdk.material_static_path(project,job,query)
                direct=client.post(endpoint+'/path',headers=headers[0],json=query.model_dump(mode='json'))
                assert direct.status_code==200 and direct.json()==page.model_dump(mode='json')
                rows.extend(page.rows);pages.append(page.model_dump(mode='json'))
                if page.next_offset is None:break
                query=query.model_copy(update={'offset':page.next_offset})
            expected_count=len(request.targets)+(2 if mode=='preload' else 0)
            assert len(rows)==expected_count
            for row in rows:
                if row.phase=='preload':
                    assert row.load_factor==0.0 and row.base_wrench_global_origin[2]==pytest.approx(100*row.target,rel=1e-9)
                    continue
                force=row.target if request.control=='load' else (row.target/(27/(3*200e9*8e-6)+9/1e7)
                    if row.target<=1000/3*(27/(3*200e9*8e-6)+9/1e7) else
                    1000/3+(row.target-1000/3*(27/(3*200e9*8e-6)+9/1e7))/(27/(3*200e9*8e-6)+9/(0.02*1e7)))
                angle=3*force/1e7 if 3*force<=1000 else 0.0001+(3*force-1000)/(0.02*1e7)
                expected=force*27/(3*200e9*8e-6)+3*angle
                assert row.load_factor==pytest.approx(force,rel=1e-9)
                assert row.monitor_displacement==pytest.approx(expected,rel=1e-9,abs=1e-13)
                assert row.base_wrench_global_origin[1]==pytest.approx(-force,rel=1e-9)
            state_query=MaterialStateQuery(step=rows[-1].step,limit=100)
            for route,method in [('hinges',sdk.material_static_hinges),('dofs',sdk.material_static_dofs),('iterations',sdk.material_static_iterations)]:
                page=method(project,job,state_query)
                response=client.post(endpoint+'/'+route,headers=headers[0],json=state_query.model_dump(mode='json'))
                assert response.status_code==200 and response.json()==page.model_dump(mode='json')
                assert page.rows
            last_hinge=sdk.material_static_hinges(project,job,state_query).rows[0]
            assert abs(last_hinge.moment)==pytest.approx(3*rows[-1].load_factor,rel=1e-9)
        assert sdk.submit_material_static(project,plan,submission,key).job.job_id==job
        assert client.get(endpoint,headers=headers[2]).status_code==404
        with admin_engine.connect() as conn:
            published=conn.scalar(select(func.count()).select_from(ArtifactRow).where(ArtifactRow.job_id==job,ArtifactRow.state=='published'))
            assert published==(0 if status.job.state=='failed' else 1)
            assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id==project,JobRow.kind=='material_static'))==1
            inventory(conn,app.state.artifacts.store.store_id,code='BACKUP_INVALID')
        (completion_evidence('R18')/(mode+'-worker.json')).write_text(json.dumps(dict(
            status=status.model_dump(mode='json'),sdk_exact_readback=True,no_fallback=True),indent=2),encoding='utf-8')
