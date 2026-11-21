"""Actual R17 HTTP/PG/Worker/native child publication and mechanism refusal."""

import json

import pytest
from sqlalchemy import func, select
from sqlalchemy import update
from sqlalchemy.exc import DBAPIError

from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import ArtifactRow, JobRow
from fea_backend.infrastructure.db.unilateral import PostgresAxialPublisher
from fea_backend.workers.runner.unilateral_task import AxialRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r16_limits import scope
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.numerical.native3d.test_unilateral_qualification import canonical

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize('finish', ['success', 'mechanism'])
def test_actual_axial_worker_and_source_queries(direct_http, pipeline, admin_engine, tmp_path, finish):
    client, headers, worker, app = direct_http
    document, settings = canonical()
    document['load_cases'].append(dict(id='case:reverse', kind='linear_static', patterns=[dict(pattern_id='pattern:1', factor=-1)]))
    if finish == 'success':
        document['elements'].append({**document['elements'][0], 'id': 'e1'})
        assignments = [dict(element_id='e0', behavior='tension_only'), dict(element_id='e1', behavior='compression_only')]
    else:
        assignments = [dict(element_id='e0', behavior='tension_only')]
    settings = type(settings).model_validate({**settings.model_dump(mode='json'),
        'assignments': assignments, 'case_ids': ['case:1', 'case:reverse']})
    prefix, url = scope(direct_http, pipeline, document, cases=settings.case_ids)
    response = client.post(url+'/axial-review', headers=headers[0], json=dict(
        settings=settings.model_dump(mode='json'), wall_time_seconds=60, memory_mib=512))
    assert response.status_code == 200, response.text
    review = response.json()
    assert review['task'] and not review['issues'], review
    body = dict(task=review['task'], expected_review_hash=review['review_hash'])
    auth = {**headers[0], 'Idempotency-Key': 'r17-'+finish+'-actual'}
    response = client.post(url+'/axial-jobs', headers=auth, json=body)
    assert response.status_code == 202, response.text
    job_id = response.json()['job']['job_id']
    worker.axial_runner = AxialRunner(worker.queue, app.state.jobs, app.state.artifacts,
        PostgresAxialPublisher(worker.queue), tmp_path/'axial-work', worker.shutdown)
    result = worker.tick()
    assert result is not None and str(result.job_id) == job_id
    endpoint = prefix+'/axial-jobs/'+job_id
    response = client.get(endpoint, headers=headers[0])
    assert response.status_code == 200, response.text
    status = response.json()
    assert status['job']['reserved_ms'] == 0 and status['job']['attempt_count'] == 1
    if finish == 'success':
        assert status['job']['state'] == 'succeeded', status
        assert status['diagnostic'] is None
        assert status['output']['measurements']['isolation'] == 'windows-job-object/1'
        for case, force, active in [('case:1', -10, [False, True]), ('case:reverse', 10, [True, False])]:
            pages = {}
            for route in ['states', 'dofs', 'transitions']:
                response = client.post(endpoint+'/'+route, headers=headers[0], json=dict(case_id=case, offset=0, limit=100))
                assert response.status_code == 200, response.text
                pages[route] = response.json()
            states = pages['states']['rows']
            assert [m['active'] for m in states] == active
            assert sum(m['axial_force_n'] for m in states) == pytest.approx(force, abs=1e-12)
            tip = next(r for r in pages['dofs']['rows'] if (r['node_id'], r['dof']) == ('n1', 'UX'))
            assert tip['displacement'] == pytest.approx(force*3/(200e9*0.01), abs=1e-18)
            assert pages['transitions']['rows'][0]['trial_active'] == ['e0', 'e1']
            assert len(pages['transitions']['rows']) == 2
    else:
        assert status['job']['state'] == 'failed' and status['job']['error_code'] == 'UNILATERAL_MECHANISM', status
        assert status['output'] is None
        trace = status['diagnostic']['report']['diagnostic']
        assert trace['case_id'] == 'case:1' and trace['failed_iteration'] == 1
        assert trace['completed_iterations'] == 1 and trace['active_member_count'] == 0
        assert trace['inactive_member_ids'] == ['e0']
        assert trace['history'][0]['changed_member_ids'] == ['e0']
        assert trace['state_policy'] == 'uncommitted_trial_discarded'
        altered = json.loads(json.dumps(status['diagnostic']))
        altered['report']['diagnostic']['case_id'] = 'case:reverse'
        with pytest.raises(DBAPIError):
            with admin_engine.begin() as conn:
                conn.execute(update(JobRow).where(JobRow.id == job_id).values(task_diagnostic=altered))
        assert client.get(endpoint, headers=headers[0]).json() == status
    repeated = client.post(url+'/axial-jobs', headers=auth, json=body)
    assert repeated.status_code == 202 and repeated.json()['job']['job_id'] == job_id
    # scopes[1] uses the same tenant owner; scopes[2] is the foreign tenant.
    assert client.get(endpoint, headers=headers[1]).status_code == 200
    assert client.get(endpoint, headers=headers[2]).status_code in (403, 404)
    with admin_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(ArtifactRow).where(
            ArtifactRow.job_id == job_id, ArtifactRow.state == 'published')) == (1 if finish == 'success' else 0)
        inventory(conn, app.state.artifacts.store.store_id, code='BACKUP_INVALID')
    (completion_evidence('R17')/(finish+'-worker.json')).write_text(json.dumps(dict(
        status=status, independent_cases=finish=='success', no_fallback=True), indent=2), encoding='utf-8')
