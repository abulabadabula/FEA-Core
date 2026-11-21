"""Actual native material Worker/SDK layer pages, output budget and source guards."""

import json
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from fea_backend.domain.material_static_task import MaterialLayerQuery, MaterialPathQuery, MaterialStaticRequest, MaterialStaticSubmission
from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import ArtifactRow, JobRow
from fea_backend.sdk.client import FEAClient
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_r18_limits import runner, terminal
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.numerical.native3d.test_layered_qualification import document, settings, definition, uniaxial_path
from fea_backend.solvers.native.connected3d.verification import POLICY

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def scope(direct_http,pipeline,document):
    client,headers,_,_=direct_http
    prefix,revision=save(direct_http,pipeline,CanonicalModel.model_validate(document).model_dump(mode='json'))
    response=client.post(prefix+'/analysis-plans',headers=headers[0],json=dict(revision_id=revision,
        request=dict(analysis=dict(kind='linear_static',case_ids=['case'],output_fields=['nodal_translation','support_force','member_force'],
            wall_time_seconds=60,memory_mib=512),settings=dict(compiler=POLICY.model_dump(mode='json')))))
    assert response.status_code==201,response.text
    return prefix,prefix+'/analysis-plans/'+response.json()['plan']['plan_id']


@pytest.mark.parametrize('mode',['cyclic','output_budget','nonconvergence'])
def test_layered_worker_sdk_exact_state_pages_and_bounded_failure(direct_http,pipeline,admin_engine,tmp_path,mode):
    client,headers,_,app=direct_http
    request=settings(32,targets=[0.0]*1000) if mode=='output_budget' else settings()
    if mode=='nonconvergence': request=settings(newton=dict(max_iterations=2))
    prefix,url=scope(direct_http,pipeline,document())
    project=pipeline[3][0].project_id;plan=UUID(url.rsplit('/',1)[1]);key='r19-'+uuid4().hex
    token=headers[0]['Authorization'].removeprefix('Bearer ')
    with FEAClient('http://127.0.0.1',token,transport=client._transport) as sdk:
        review=sdk.review_material_static(project,plan,MaterialStaticRequest(definition=definition(request),wall_time_seconds=60,memory_mib=512))
        assert review.task is not None and not review.issues,review
        submission=MaterialStaticSubmission(task=review.task,expected_review_hash=review.review_hash)
        job=sdk.submit_material_static(project,plan,submission,key).job.job_id
        worker=runner(direct_http,tmp_path);result=worker.tick()
        assert result is not None and result.job_id==job
        status=sdk.material_static_status(project,job);endpoint=prefix+'/material-static-jobs/'+str(job)
        pages=[]
        if mode!='cyclic':
            expected='INELASTIC_RESOURCE_LIMIT' if mode=='output_budget' else 'NONLINEAR_NONCONVERGENCE'
            assert status.job.state=='failed' and status.job.error_code==expected,status
            assert status.output is None
            if mode=='output_budget':
                assert status.diagnostic is None
                terminal(direct_http,admin_engine,prefix,str(job),'failed')
            else:
                assert status.diagnostic is not None and status.diagnostic.report.matches(status.source,expected)
                trace=status.diagnostic.report.diagnostic
                assert trace.last_committed_step==-1 and trace.failed_step==0 and trace.hinge_count==0
                assert trace.state_policy=='uncommitted_trial_discarded'
            response=client.post(endpoint+'/layers',headers=headers[0],json=dict(step=0,element_id='shell'))
            assert response.status_code>=400
        else:
            assert status.job.state=='succeeded' and status.output is not None,status
            assert status.output.measurements.isolation=='windows-job-object/1'
            path=sdk.material_static_path(project,job,MaterialPathQuery(monitor_node='n1',monitor_dof='UX'))
            for sample,(stress,plastic,accumulated) in zip(path.rows,uniaxial_path(request.targets),strict=True):
                assert sample.monitor_displacement==sample.control_displacement
                assert sample.monitor_displacement==pytest.approx(sample.target,rel=1e-12,abs=1e-15)
                assert sample.load_factor==pytest.approx(stress*.1,rel=1e-8,abs=1e-10)
                assert sample.base_wrench_global_origin[0]==pytest.approx(-stress*.1,rel=1e-8,abs=1e-10)
                query=MaterialLayerQuery(step=sample.step,element_id='shell',limit=50)
                rows=[]
                while True:
                    page=sdk.material_static_layers(project,job,query)
                    response=client.post(endpoint+'/layers',headers=headers[0],json=query.model_dump(mode='json'))
                    assert response.status_code==200 and response.json()==page.model_dump(mode='json')
                    assert len(response.content)<=1048576
                    assert page.artifact_checksum==status.output.artifact.checksum and page.step==sample.step
                    rows.extend(page.rows);pages.append(page.model_dump(mode='json'))
                    if page.next_offset is None:break
                    query=query.model_copy(update={'offset':page.next_offset})
                assert len(rows)==72 and len({row.id for row in rows})==72
                assert {(p.in_plane_point,p.layer_index,p.thickness_point) for p in rows}=={(g,l,z) for g in range(4) for l in range(6) for z in range(3)}
                for row in rows:
                    assert row.stress==pytest.approx([stress,0,0],abs=1e-7)
                    assert row.plastic_strain==pytest.approx([plastic,-plastic/2,-plastic/2,0,0,0],abs=1e-11)
                    assert row.equivalent_plastic_strain==pytest.approx(accumulated,abs=1e-11)
                    assert row.strain_zz==pytest.approx(-plastic/2,abs=1e-11)
                    assert row.constitutive=='plane_stress_j2_isotropic_hardening/1' and row.transverse_shear=='elastic'
            for bad in [dict(step=5,element_id='shell'),dict(step=0,element_id='missing'),dict(step=0,element_id='shell',offset=73),dict(step=0,element_id='shell',limit=101)]:
                response=client.post(endpoint+'/layers',headers=headers[0],json=bad)
                assert response.status_code in {400,404,409,422},response.text
            foreign=client.post(endpoint+'/layers',headers=headers[2],json=dict(step=0,element_id='shell'))
            assert foreign.status_code==404
        assert status.job.reserved_ms==0 and status.job.attempt_count==1
        assert sdk.submit_material_static(project,plan,submission,key).job==status.job
        with admin_engine.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id==project,JobRow.kind=='material_static'))==1
            assert conn.scalar(select(func.count()).select_from(ArtifactRow).where(ArtifactRow.job_id==job,ArtifactRow.state=='published'))==(1 if mode=='cyclic' else 0)
            inventory(conn,app.state.artifacts.store.store_id,code='BACKUP_INVALID')
        (completion_evidence('R19')/(mode+'-worker.json')).write_text(json.dumps(dict(status=status.model_dump(mode='json'),
            exact_sdk_http_readback=True,pages=pages,no_duplicate_jobs=True),indent=2),encoding='utf-8')


def test_review_rejects_physical_thickness_conflict_without_job(direct_http,pipeline,admin_engine):
    client,headers,_,_=direct_http
    prefix,url=scope(direct_http,pipeline,document())
    request=settings();value=definition(request).model_dump(mode='json')
    value['settings']['constitutive']['shells'][0]['layers'][0]['thickness']*=.5
    response=client.post(url+'/material-static-review',headers=headers[0],json=dict(definition=value,wall_time_seconds=60,memory_mib=512))
    assert response.status_code==200,response.text
    review=response.json();assert review['task'] is None and any(i['code']=='LAYER_THICKNESS_MISMATCH' for i in review['issues'])
    with admin_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id==pipeline[3][0].project_id))==0
    (completion_evidence('R19')/'review-thickness.json').write_text(json.dumps(review,indent=2),encoding='utf-8')


@pytest.mark.parametrize('fault',['cst_thick','missing_shell_policy'])
def test_unsupported_surface_plan_returns_issues_instead_of_internal_error(direct_http,pipeline,admin_engine,fault):
    client,headers,_,_=direct_http
    doc=document();policy=POLICY
    if fault=='cst_thick':
        doc['nodes']=doc['nodes'][:3];doc['supports']=doc['supports'][:3]
        doc['elements'][0]['node_ids']=['n0','n1','n2']
    else:policy=POLICY.model_copy(update={'shell_policy':'reject'})
    prefix,revision=save(direct_http,pipeline,CanonicalModel.model_validate(doc).model_dump(mode='json'))
    response=client.post(prefix+'/analysis-plans',headers=headers[0],json=dict(revision_id=revision,
        request=dict(analysis=dict(kind='linear_static',case_ids=['case'],output_fields=['nodal_translation'],wall_time_seconds=60,memory_mib=512),
            settings=dict(compiler=policy.model_dump(mode='json')))))
    assert response.status_code in {400,409,422},response.text
    assert any(i['code']=='SPATIAL_DOF_EMPTY' for i in response.json()['issues']),response.text
    with admin_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id==pipeline[3][0].project_id))==0
    (completion_evidence('R19')/('plan-'+fault+'.json')).write_text(json.dumps(response.json(),indent=2),encoding='utf-8')
