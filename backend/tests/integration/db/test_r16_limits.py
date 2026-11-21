"""Real P-Delta worker cancellation boundaries and fail-closed resource limits."""

import json
import threading
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import ArtifactRow, AttemptRow, JobRow
from fea_backend.infrastructure.db.pdelta import PostgresPDeltaPublisher
from fea_backend.workers.runner import advanced
from fea_backend.workers.runner.pdelta_task import PDeltaRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.numerical.native3d.test_advanced3d import column
from tests.reliability.workers.test_process import wait_dead

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def scope(direct_http, pipeline, document, cases=('case:1',)):
    client, headers, _, _ = direct_http
    prefix, revision = save(direct_http, pipeline, CanonicalModel.model_validate(document).model_dump(mode='json'))
    request = dict(analysis=dict(kind='linear_static', case_ids=list(cases),
        output_fields=['nodal_translation', 'support_force', 'member_force'], wall_time_seconds=60, memory_mib=512),
        settings=dict(compiler=dict(constraint_policy='spatial_rigid_3d')))
    response = client.post(prefix + '/analysis-plans', headers=headers[0], json=dict(revision_id=revision, request=request))
    assert response.status_code == 201, response.text
    return prefix, prefix + '/analysis-plans/' + response.json()['plan']['plan_id']


def submit(direct_http, url, *, wall=60, memory=512, **settings):
    client, headers, _, _ = direct_http
    response = client.post(url + '/pdelta-review', headers=headers[0], json=dict(
        settings=dict(case_ids=['case:1'], **settings), wall_time_seconds=wall, memory_mib=memory))
    assert response.status_code == 200, response.text
    review = response.json()
    assert review['task'] is not None and not review['issues'], review
    body = dict(task=review['task'], expected_review_hash=review['review_hash'])
    auth = {**headers[0], 'Idempotency-Key': 'r16-limit-' + uuid4().hex}
    response = client.post(url + '/pdelta-jobs', headers=auth, json=body)
    assert response.status_code == 202, response.text
    return UUID(response.json()['job']['job_id']), body, auth


def runner(direct_http, tmp_path, publisher=None):
    _, _, worker, app = direct_http
    worker.pdelta_runner = PDeltaRunner(worker.queue, app.state.jobs, app.state.artifacts,
        publisher or PostgresPDeltaPublisher(worker.queue), tmp_path / 'pdelta-work', worker.shutdown)
    return worker


def observe_process(monkeypatch, started=None):
    original = advanced.run_process
    measurements, limits_seen = [], []

    def observed(argv, directory, limits, cancel):
        limits_seen.append(limits)
        def tick():
            progress = directory / 'progress.jsonl'
            if started is not None and progress.exists() and b'"phase":"solving"' in progress.read_bytes():
                started.set()
        result = original(argv, directory, limits, cancel, tick=tick)
        measurements.append(result)
        return result

    monkeypatch.setattr(advanced, 'run_process', observed)
    return measurements, limits_seen


def terminal(direct_http, admin_engine, prefix, job_id, state, *, staged=False, attempt_state=None):
    client, headers, _, app = direct_http
    response = client.get(prefix + f'/pdelta-jobs/{job_id}', headers=headers[0])
    assert response.status_code == 200, response.text
    status = response.json()
    assert status['job']['state'] == state, status
    assert status['job']['reserved_ms'] == 0 and status['job']['attempt_count'] == 1
    assert status.get('output') is None and status.get('diagnostic') is None
    with admin_engine.connect() as conn:
        attempts = list(conn.execute(select(AttemptRow.id, AttemptRow.state, AttemptRow.finished_at).where(AttemptRow.job_id == job_id)))
        assert len(attempts) == 1 and attempts[0].state == (attempt_state or state) and attempts[0].finished_at is not None
        artifacts = list(conn.execute(select(ArtifactRow.state).where(ArtifactRow.job_id == job_id)))
        assert not any(a.state == 'published' for a in artifacts)
        if staged: assert artifacts and all(a.state == 'staged' for a in artifacts)
        assert inventory(conn, app.state.artifacts.store.store_id, code='BACKUP_INVALID').jobs >= 1
    return status


@pytest.mark.parametrize('boundary', ['solving', 'publication'])
def test_active_pdelta_cancellation(direct_http, pipeline, admin_engine, tmp_path, monkeypatch, boundary):
    client, headers, _, _ = direct_http
    entered, release = threading.Event(), threading.Event()
    observations, _ = observe_process(monkeypatch, entered if boundary == 'solving' else None)
    prefix, url = scope(direct_http, pipeline, column(80 if boundary == 'solving' else 2, 15000))
    job_id, body, auth = submit(direct_http, url, load_steps=100 if boundary == 'solving' else 4)
    publisher = PostgresPDeltaPublisher(direct_http[2].queue)

    class PublicationGate:
        def publish(self, *args):
            entered.set()
            assert release.wait(15), 'Cancellation did not release publication gate'
            return publisher.publish(*args)

    worker = runner(direct_http, tmp_path, PublicationGate() if boundary == 'publication' else None)
    results, errors = [], []
    def work():
        try: results.append(worker.tick())
        except BaseException as error: errors.append(error)
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    try:
        assert entered.wait(40), 'Native child/publication boundary not reached'
        assert client.get(prefix + f'/pdelta-jobs/{job_id}', headers=headers[0]).json()['job']['state'] == 'running'
        response = client.post(prefix + f'/analysis-jobs/{job_id}/cancel', headers=headers[0])
        assert response.status_code == 200 and response.json()['state'] == 'cancel_requested', response.text
    finally:
        release.set()
        thread.join(timeout=45)
        if thread.is_alive():
            worker.shutdown.set(); thread.join(timeout=10)
    assert not thread.is_alive() and not errors, errors
    assert results and results[0].job_id == job_id
    status = terminal(direct_http, admin_engine, prefix, job_id, 'cancelled', staged=boundary == 'publication')
    assert status['job']['error_code'] == 'CANCELLED'
    assert len(observations) == 1
    assert observations[0].error_code == ('CANCELLED' if boundary == 'solving' else None)
    wait_dead(observations[0].pid)
    retry = client.post(url + '/pdelta-jobs', headers=auth, json=body)
    assert retry.status_code == 202 and retry.json()['job'] == status['job']
    assert client.post(prefix + f'/analysis-jobs/{job_id}/cancel', headers=headers[0]).status_code == 200
    evidence = dict(boundary=boundary, state=status['job']['state'], error_code=status['job']['error_code'],
        measurements=observations[0].model_dump(mode='json'), no_published_result=True, reserved_ms=0)
    (completion_evidence('R16') / f'cancel-{boundary}.json').write_text(json.dumps(evidence, indent=2), encoding='utf-8')


@pytest.mark.parametrize('limit', ['wall', 'reduced_dofs', 'memory'])
def test_pdelta_resource_failures(direct_http, pipeline, admin_engine, tmp_path, monkeypatch, limit):
    client, _, _, _ = direct_http
    observations, limits_seen = observe_process(monkeypatch)
    prefix, url = scope(direct_http, pipeline, column(80 if limit == 'wall' else 2, 15000))
    job_id, body, auth = submit(direct_http, url, wall=3 if limit == 'wall' else 60,
        memory=32 if limit == 'memory' else 512,
        load_steps=100 if limit == 'wall' else 4, max_reduced_dofs=1 if limit == 'reduced_dofs' else 600)
    worker = runner(direct_http, tmp_path)
    result = worker.tick()
    reaped = limit == 'wall' and result is None
    if reaped:
        # Deadline clips the lease: a stale worker must not settle. The production
        # recovery path owns the failed job/expired-attempt accounting transition.
        assert worker.queue.reap() == (job_id,)
        assert worker.queue.reap() == ()
    else:
        assert result is not None and result.job_id == job_id
    status = terminal(direct_http, admin_engine, prefix, job_id, 'failed', attempt_state='expired' if reaped else None)
    allowed = {'wall': {'WALL_TIME_LIMIT'}, 'reduced_dofs': {'ADVANCED_RESOURCE_LIMIT'},
        'memory': {'OUT_OF_MEMORY', 'PROCESS_CRASH'}}
    assert status['job']['error_code'] in allowed[limit], status
    assert len(observations) == len(limits_seen) == 1
    wait_dead(observations[0].pid)
    if limit == 'memory': assert limits_seen[0].memory_mib == 32
    if limit == 'wall': assert observations[0].error_code == 'WALL_TIME_LIMIT' and limits_seen[0].wall_seconds <= 3
    retry = client.post(url + '/pdelta-jobs', headers=auth, json=body)
    assert retry.status_code == 202 and retry.json()['job'] == status['job']
    evidence = dict(limit=limit, error_code=status['job']['error_code'], reaper_recovery=reaped,
        configured=limits_seen[0].model_dump(mode='json'), measurements=observations[0].model_dump(mode='json'),
        no_published_result=True, reserved_ms=0)
    (completion_evidence('R16') / f'limit-{limit}.json').write_text(json.dumps(evidence, indent=2), encoding='utf-8')


def test_pdelta_iteration_budget_refused_before_admission(direct_http, pipeline, admin_engine):
    client, headers, _, _ = direct_http
    document = column(2, 15000)
    document['load_combinations'] = [dict(id=f'combination:{i}', kind='linear_add', cases=[dict(case_id='case:1', factor=1.0)]) for i in range(10)]
    cases = ['case:1'] + [f'combination:{i}' for i in range(10)]
    prefix, url = scope(direct_http, pipeline, document, cases)
    project = pipeline[3][0].project_id
    with admin_engine.connect() as conn:
        before = conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id == project))
    response = client.post(url + '/pdelta-review', headers=headers[0], json=dict(settings=dict(
        case_ids=cases, load_steps=100, max_iterations=100), wall_time_seconds=60, memory_mib=512))
    assert response.status_code == 200, response.text
    review = response.json()
    assert review['task'] is None and any(i['code'] == 'PDELTA_RESOURCE_LIMIT' for i in review['issues'])
    with admin_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id == project)) == before
