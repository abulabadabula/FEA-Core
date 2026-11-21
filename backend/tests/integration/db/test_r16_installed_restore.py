"""Current noneditable P-Delta CLI worker, then actual backup/restore with exact API readback."""

import json
import math
import os
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import select

from fea_backend.infrastructure.db.mappings import CredentialRow
from fea_backend.infrastructure.identity.admin import write_private_file
from fea_backend.infrastructure.identity.tokens import token_digest
from fea_backend.solvers.native.advanced3d.common import source_hash
from tests.evidence import completion_evidence
from tests.integration.db.test_r13_resources import installed_runtime as installed_runtime
from tests.integration.db.test_r16_limits import scope, submit
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.integration.db.test_recovery import PG_BIN, empty_database
from tests.numerical.native3d.test_advanced3d import column

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]
BACKEND = Path(__file__).resolve().parents[3]


def test_installed_pdelta_worker_and_restore(direct_http, pipeline, admin_engine, admin_url,
        app_url, queue_engine, tmp_path, installed_runtime):
    client, headers, _, app = direct_http
    document = column(12, 15000)
    document['elements'][0]['end_geometry'] = dict(rigid_length_i=0.1)
    document['elements'][-1]['end_geometry'] = dict(rigid_length_j=0.05)
    prefix, url = scope(direct_http, pipeline, document)
    success, _, _ = submit(direct_http, url)
    failure, _, _ = submit(direct_http, url, load_steps=1, max_iterations=2)
    strong_critical = math.pi**2 * (200e9 * 8e-6) / (4 * 3.0**2)
    _, instability_url = scope(direct_http, pipeline, column(16, 0.6 * strong_critical, 1000.0))
    instability, _, _ = submit(direct_http, instability_url)
    pending, _, _ = submit(direct_http, url)
    settings = app.state.settings
    private_env = tmp_path / 'worker.env'
    env_values = dict(FEA_PROFILE='local', FEA_DATABASE_URL=app_url,
        FEA_WORKER_DATABASE_URL=queue_engine.url.render_as_string(hide_password=False),
        FEA_SOLVER_ALLOWLIST=json.dumps(['native-connected-3d']), FEA_DATA_DIR=str(settings.data_dir),
        FEA_ARTIFACT_BACKEND='local', FEA_QUEUE_POLICY=settings.queue_policy.model_dump_json(),
        FEA_WORKER_PROCESSES='1', FEA_BLAS_THREADS='1')
    write_private_file(private_env, '\n'.join(f'{k}={json.dumps(v)}' for k,v in env_values.items())+'\n')
    runtime_root = Path(os.environ['FEA_R16_INSTALLED_ROOT']).resolve()
    wheel = runtime_root / 'wheels/fea_backend-0.1.0-py3-none-any.whl'
    out = completion_evidence('R16')
    token = headers[0]['Authorization'].removeprefix('Bearer ')

    def invoke(action, config):
        request = tmp_path / f'{action}-private.json'
        write_private_file(request, json.dumps(config))
        receipt = tmp_path / f'{action}.json'
        result = subprocess.run([installed_runtime, '-I', str(BACKEND / 'scripts/qualify_r16_installed.py'),
            '--action', action, '--config', str(request), '--workspace', str(BACKEND.parent),
            '--wheel', str(wheel), '--expected-source', source_hash(), '--output', str(receipt)],
            env={k:v for k,v in os.environ.items() if not k.startswith('FEA_') and k != 'PYTHONPATH'},
            cwd=tmp_path, capture_output=True, text=True, encoding='utf-8', timeout=240,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        # Operational messages must never expose test DSNs/passwords/tokens.
        diagnostic = result.stdout + result.stderr
        for secret in [token, app_url, admin_url, env_values['FEA_WORKER_DATABASE_URL']]:
            diagnostic = diagnostic.replace(secret, '[REDACTED]')
        (out / f'installed-{action}.log').write_text(diagnostic, encoding='utf-8')
        assert result.returncode == 0, diagnostic
        value = json.loads(receipt.read_text(encoding='utf-8'))
        assert value['status'] == 'passed'
        (out / f'installed-{action}.json').write_text(json.dumps(value, indent=2), encoding='utf-8')
        return value

    worker = invoke('worker', dict(source_url=admin_url, env_file=str(private_env), ticks=3))
    assert [r['job_id'] for r in worker['worker_cli_records']] == [str(success), str(failure), str(instability)]
    success_status = client.get(prefix + f'/pdelta-jobs/{success}', headers=headers[0]).json()
    failure_status = client.get(prefix + f'/pdelta-jobs/{failure}', headers=headers[0]).json()
    instability_status = client.get(prefix + f'/pdelta-jobs/{instability}', headers=headers[0]).json()
    assert success_status['job']['state'] == 'succeeded' and success_status['output']['members']
    assert failure_status['job']['state'] == 'failed' and failure_status['diagnostic']
    assert instability_status['job']['state'] == 'failed' and instability_status['output'] is None
    trace = instability_status['diagnostic']['report']['diagnostic']
    assert trace['error_code'] == 'ADVANCED_INSTABILITY' and trace['failed_step'] == 4
    assert trace['failed_iteration'] == 2 and trace['failure_phase'] == 'reduced_solve'
    assert success_status['output']['measurements']['isolation'] == 'windows-job-object/1'
    readbacks = []
    for job, status in [(success, success_status), (failure, failure_status), (instability, instability_status)]:
        queries = []
        if job == success:
            member = next(m for m in status['output']['members'] if m['source_id'] == 'e0')
            for route, body in [
                ('responses', dict(case_id='case:1', offset=199, limit=200)),
                ('iterations', dict(case_id='case:1', offset=0, limit=200)),
                ('deformation', dict(case_id='case:1')),
                ('member', dict(case_id='case:1', analysis_id=member['analysis_id'])),
            ]:
                response = client.post(prefix + f'/pdelta-jobs/{job}/' + route, headers=headers[0], json=body)
                assert response.status_code == 200, response.text
                queries.append(dict(route=route, body=body, expected=response.json()))
        readbacks.append(dict(job_id=str(job), status=status, queries=queries))
    with admin_engine.connect() as conn:
        credential = conn.scalar(select(CredentialRow.id).where(CredentialRow.token_hash == token_digest(token)))
    with empty_database(admin_url) as target_url:
        restored = invoke('restore', dict(source_url=admin_url, target_url=target_url,
            archive=str(tmp_path / 'archive'), destination=str(tmp_path / 'restored'), pg_bin=str(PG_BIN.resolve()),
            credential_id=str(credential), old_token=token, prefix=prefix, pending_id=str(pending),
            readbacks=readbacks, settings=dict(profile='local', data_dir=str(settings.data_dir),
                solver_allowlist=['native-connected-3d'], artifact_backend='local',
                queue_policy=settings.queue_policy.model_dump(mode='json'), artifact_max_bytes=settings.artifact_max_bytes,
                analysis_wall_time_seconds=settings.analysis_wall_time_seconds,
                analysis_memory_mib=settings.analysis_memory_mib, analysis_max_dofs=settings.analysis_max_dofs)))
        assert restored['exact_job_readbacks'] == 3 and restored['queued_old_authority_cancelled_without_attempt']
        assert restored['fresh_authority_reanalysis'] and restored['fresh_signed_queries_exact'] == 4
        assert client.get(prefix + '/pdelta-jobs/' + restored['fresh_job_id'], headers=headers[0]).status_code == 404
    assert client.get('/api/v1/auth/me', headers=headers[0]).status_code == 200
    original = client.get(prefix + f'/pdelta-jobs/{pending}', headers=headers[0]).json()
    assert original['job']['state'] == 'queued' and original['job']['attempt_count'] == 0
    assert client.get(prefix + f'/pdelta-jobs/{success}', headers=headers[0]).json() == success_status
