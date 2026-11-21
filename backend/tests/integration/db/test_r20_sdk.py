"""Actual nonlinear direct SDK ranges and immutable revision projection checks."""
import copy
import json
from uuid import UUID
import pytest
from sqlalchemy import select,text,update
from sqlalchemy.exc import IntegrityError

from fea_backend.domain.direct_history_task import DirectChannelQuery,DirectPeakQuery,DirectMotionQuery,DirectHingeQuery,DirectSubmission
from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import RevisionRow
from fea_backend.sdk.client import FEAClient
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_r20_limits import admit,runner
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http,direct_store as direct_store,jobs as jobs,pipeline as pipeline,registry as registry,
)
from tests.numerical.native3d.test_direct_qualification import settings,definition,scalar_reference
from fea_backend.solvers.native.frame3d.verification import benchmark_model

pytestmark=[pytest.mark.postgres,pytest.mark.windows_process]


def test_nonlinear_sdk_exact_multiblock_channels_motion_and_unsampled_peak(direct_http,pipeline,admin_engine,tmp_path):
    request=settings(7);expected=scalar_reference(request)
    prefix,url,job,body,auth=admit(direct_http,pipeline,benchmark_model(),definition(request).model_dump(mode='json'))
    value=runner(direct_http,tmp_path).tick();assert value is not None and str(value.job_id)==job
    client,headers,_,app=direct_http;project=pipeline[3][0].project_id;identity=UUID(job)
    with FEAClient('http://127.0.0.1',headers[0]['Authorization'].removeprefix('Bearer '),transport=client._transport) as sdk:
        status=sdk.direct_history_status(project,identity)
        assert status.job.state=='succeeded' and status.output is not None,status
        assert len(status.output.index.blocks)>1
        metadata=sdk.direct_history_metadata(project,identity)
        assert metadata.sample_count==36
        for field,column in [('displacements',0),('velocities',1),('relative_accelerations',2),('absolute_accelerations',3)]:
            query=DirectChannelQuery(node_id='node:j',dof='UY',field=field,limit=128)
            page=sdk.direct_history_channel(project,identity,query)
            response=client.post(prefix+f'/direct-history-jobs/{job}/channel',headers=headers[0],json=query.model_dump(mode='json'))
            assert response.status_code==200 and response.json()==page.model_dump(mode='json')
            for row in page.rows:assert row.value==pytest.approx(expected[row.step,column],rel=2e-8,abs=2e-10)
        motion_query=DirectMotionQuery(offset=15,limit=8)
        motion=sdk.direct_history_motion(project,identity,motion_query)
        assert len(motion.frames)==8 and motion.frames[0].sample_index==15 and motion.frames[-1].sample_index==22
        peak=sdk.direct_history_peak(project,identity,DirectPeakQuery(node_id='node:j',dof='UY',field='displacements'))
        assert peak.minimum==pytest.approx(float(expected[:,0].min()),abs=1e-11)
        hinges=sdk.direct_history_hinges(project,identity,DirectHingeQuery(sample_index=35))
        assert hinges.step==240 and hinges.rows[0].accumulated_rotation>0
        assert sdk.submit_direct_history(project,UUID(url.rsplit('/',1)[1]),
            DirectSubmission.model_validate(body),auth['Idempotency-Key']).job==status.job
        with admin_engine.connect() as conn:inventory(conn,app.state.artifacts.store.store_id,code='BACKUP_INVALID')
        (completion_evidence('R20')/'nonlinear-sdk.json').write_text(json.dumps(dict(status=status.model_dump(mode='json'),
            exact_sdk_http_readback=True,motion_spans_blocks=True,peak=peak.model_dump(mode='json')),indent=2),encoding='utf-8')


def test_large_numeric_revision_is_readable_but_changed_jsonb_mirror_is_refused(direct_http,pipeline,admin_engine):
    client,headers,_,_=direct_http
    doc=benchmark_model();source=definition(settings()).model_dump(mode='json')
    source['settings']['constitutive']['hinges'][0]['yield_moment_nm']=1e30
    doc['metadata']={'direct_history':source}
    prefix,revision=save(direct_http,pipeline,CanonicalModel.model_validate(doc).model_dump(mode='json'))
    endpoint=prefix+'/revisions/'+revision
    response=client.get(endpoint,headers=headers[0]);assert response.status_code==200,response.text
    with admin_engine.connect() as conn:original=conn.scalar(select(RevisionRow.canonical_json).where(RevisionRow.id==revision))
    changed=copy.deepcopy(original)
    changed['metadata']['direct_history']['settings']['constitutive']['hinges'][0]['yield_moment_nm']+=1
    # Bypass only immutable-row triggers in this disposable DB. Preserve the
    # canonical-bytes CHECK, which must reject and roll back changed JSONB data.
    with pytest.raises(IntegrityError,match='ck_model_revisions_canonical_bytes'),admin_engine.begin() as conn:
        conn.execute(text("SET LOCAL session_replication_role='replica'"))
        conn.execute(update(RevisionRow).where(RevisionRow.id==revision).values(canonical_json=changed))
    assert client.get(endpoint,headers=headers[0]).json()==response.json()
    (completion_evidence('R20')/'jsonb-revision-integrity.json').write_text(json.dumps(dict(
        accepted_exponent_expansion=True,database_constraint_rejects_changed_integer_by_one=True,
        no_committed_corruption=True)),encoding='utf-8')
