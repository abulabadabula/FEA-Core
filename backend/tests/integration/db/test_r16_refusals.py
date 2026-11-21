"""Required R16 instability and tamper failures through actual admission/worker/publication."""

import json
import math
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from fea_backend.infrastructure.db.mappings import ArtifactRow, JobRow
from fea_backend.infrastructure.db.pdelta import PostgresPDeltaPublisher
from tests.evidence import completion_evidence
from tests.integration.db.test_r16_limits import observe_process, runner, scope, submit, terminal
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.numerical.native3d.test_advanced3d import column
from tests.reliability.workers.test_process import wait_dead

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def evidence(name, value):
    (completion_evidence('R16') / (name + '.json')).write_text(json.dumps(value, indent=2), encoding='utf-8')


def test_pdelta_instability_has_no_successful_publication(direct_http, pipeline, admin_engine, tmp_path, monkeypatch):
    observed, _ = observe_process(monkeypatch)
    strong_critical = math.pi**2 * (200e9 * 8e-6) / (4 * 3.0**2)
    prefix, url = scope(direct_http, pipeline, column(16, 0.6 * strong_critical, 1000.0))
    job_id, _, _ = submit(direct_http, url)
    result = runner(direct_http, tmp_path).tick()
    assert result is not None and result.job_id == job_id
    client, headers, _, app = direct_http
    status = client.get(prefix + f'/pdelta-jobs/{job_id}', headers=headers[0]).json()
    assert status['job']['state'] == 'failed' and status.get('output') is None
    assert status['job']['reserved_ms'] == 0 and status['job']['attempt_count'] == 1
    trace = status['diagnostic']['report']['diagnostic']
    assert trace['case_id'] == 'case:1' and trace['failed_step'] == 4 and trace['last_converged_step'] == 3
    assert trace['error_code'] == 'ADVANCED_INSTABILITY' and trace['failed_iteration'] >= 1
    assert trace['failed_matrix_metrics'] == 'unavailable'
    with admin_engine.connect() as conn:
        assert not list(conn.scalars(select(ArtifactRow.id).where(ArtifactRow.job_id == job_id, ArtifactRow.state == 'published')))
        from fea_backend.infrastructure.backup.references import inventory
        assert inventory(conn, app.state.artifacts.store.store_id, code='BACKUP_INVALID').jobs >= 1
    assert status['job']['error_code'] == 'ADVANCED_INSTABILITY'
    assert len(observed) == 1 and observed[0].error_code is None
    wait_dead(observed[0].pid)
    evidence('instability-worker', dict(error_code=status['job']['error_code'],
        strong_axis_ratio=0.6, weak_axis_ratio=1.2, no_result=True,
        detailed_instability_trace_available=True, diagnostic=trace, measurements=observed[0].model_dump(mode='json')))


@pytest.mark.parametrize('fault', ['receipt', 'task_hash', 'descriptor'])
def test_pdelta_tampered_publication_is_refused(direct_http, pipeline, admin_engine, tmp_path, fault):
    prefix, url = scope(direct_http, pipeline, column(2, 15000))
    job_id, _, _ = submit(direct_http, url)
    publisher = PostgresPDeltaPublisher(direct_http[2].queue)

    class TamperedPublication:
        def publish(self, token, check, artifact, output, receipt):
            if fault == 'receipt':
                original = receipt.results[0]
                changed = original.model_copy(update={'values': (original.values[0] + 1.0, *original.values[1:])})
                receipt = receipt.model_copy(update={'results': (changed, *receipt.results[1:])})
            elif fault == 'task_hash':
                output = output.model_copy(update={'task_hash': 'sha256:' + '0'*64})
            else:
                artifact = artifact.model_copy(update={'checksum': 'sha256:' + '0'*64})
            return publisher.publish(token, check, artifact, output, receipt)

    result = runner(direct_http, tmp_path, TamperedPublication()).tick()
    assert result is not None and result.job_id == job_id
    status = terminal(direct_http, admin_engine, prefix, job_id, 'failed', staged=True)
    assert status['job']['error_code'] == 'PDELTA_OUTPUT_INVALID'
    evidence('tamper-' + fault, dict(fault=fault, error_code=status['job']['error_code'], no_result=True))


def test_pdelta_corrupted_staged_bytes_are_refused(direct_http, pipeline, admin_engine, tmp_path, monkeypatch):
    _, _, _, app = direct_http
    prefix, url = scope(direct_http, pipeline, column(2, 15000))
    job_id, _, _ = submit(direct_http, url)
    verify = app.state.artifacts.verify_staged
    changed = []

    def corrupt(identity, project, artifact_id):
        with admin_engine.connect() as conn:
            key = conn.scalar(select(ArtifactRow.storage_key).where(ArtifactRow.id == artifact_id))
        path = app.state.artifacts.store._path(key)
        original = path.read_bytes()
        try:
            path.write_bytes(b'!' + original[1:])
            changed.append(True)
            return verify(identity, project, artifact_id)
        finally:
            # Preserve a coherent private fixture store after proving refusal.
            path.write_bytes(original)

    monkeypatch.setattr(app.state.artifacts, 'verify_staged', corrupt)
    result = runner(direct_http, tmp_path).tick()
    assert result is not None and result.job_id == job_id and changed == [True]
    status = terminal(direct_http, admin_engine, prefix, job_id, 'failed', staged=True)
    assert status['job']['error_code'] == 'ARTIFACT_CORRUPT'
    evidence('tamper-staged-bytes', dict(error_code=status['job']['error_code'], no_result=True,
        actual_private_bytes_modified=True, fixture_bytes_restored=True))


def test_pdelta_frozen_request_tampering_never_admits_job(direct_http, pipeline, admin_engine):
    client, headers, _, _ = direct_http
    prefix, url = scope(direct_http, pipeline, column(2, 15000))
    response = client.post(url + '/pdelta-review', headers=headers[0], json=dict(
        settings=dict(case_ids=['case:1']), wall_time_seconds=60, memory_mib=512))
    assert response.status_code == 200 and response.json()['task'] is not None, response.text
    reviewed = response.json()
    project = pipeline[3][0].project_id
    with admin_engine.connect() as conn:
        before = conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id == project))
    codes = []
    for fault in ['compiled_hash', 'cases', 'review_hash']:
        body = dict(task=json.loads(json.dumps(reviewed['task'])), expected_review_hash=reviewed['review_hash'])
        if fault == 'compiled_hash': body['task']['compiled_hash'] = 'sha256:' + '0'*64
        if fault == 'cases': body['task']['settings']['case_ids'] = ['case:not-reviewed']
        if fault == 'review_hash': body['expected_review_hash'] = 'sha256:' + '0'*64
        response = client.post(url + '/pdelta-jobs', headers={**headers[0], 'Idempotency-Key': 'tamper-' + uuid4().hex}, json=body)
        assert response.status_code == 409 and response.json()['code'] == 'PDELTA_REVIEW_CONFLICT', response.text
        codes.append(response.json()['code'])
    with admin_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id == project)) == before
    evidence('tamper-admission', dict(refusals=codes, no_new_job=True))
