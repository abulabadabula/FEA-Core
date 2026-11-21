"""Built P-Delta UI -> real API/PG/Worker/Windows child, with frozen geometry views."""

import json
import math
import os
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from sqlalchemy import func, select

from fea_backend.api.app import create_app
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import ArtifactRow, JobRow
from fea_backend.infrastructure.db.pdelta import PostgresPDeltaPublisher
from fea_backend.workers.runner.pdelta_task import PDeltaRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.integration.db.test_web_workspace import TestOnlySPA

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]
BACKEND = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize('workflow', ['ordinary', 'instability', 'unsupported'])
def test_saved_pdelta_multicase_deformation_and_members(direct_http, pipeline, jobs, admin_engine, tmp_path, workflow):
    client, headers, worker, original = direct_http
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0)); listener.listen(32)
    origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
    app = create_app(original.state.settings.model_copy(update={'allowed_origins': (origin,)}))
    app.mount('/', TestOnlySPA(directory=BACKEND.parent / 'frontend/dist', html=True))
    server = uvicorn.Server(uvicorn.Config(app, http='h11', ws='none', log_config=None,
        access_log=False, timeout_graceful_shutdown=1))
    server_thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
    stop = threading.Event()
    start = tmp_path / 'start-worker'
    errors = []
    processed = []
    worker.pdelta_runner = PDeltaRunner(jobs[1], app.state.jobs, app.state.artifacts,
        PostgresPDeltaPublisher(jobs[1]), tmp_path / 'pdelta-work', worker.shutdown)

    def work():
        try:
            while not stop.wait(0.05):
                if start.exists():
                    start.unlink()
                    value = worker.tick()
                    assert value is not None and value.state == ('failed' if workflow == 'instability' else 'succeeded')
                    processed.append(str(value.job_id))
                    return
        except BaseException as error:
            errors.append(getattr(error, 'code', type(error).__name__))

    worker_thread = threading.Thread(target=work, daemon=True)
    project = pipeline[3][0].project_id
    name = 'R16 synthetic P-Delta browser'
    prefix = f'/api/v1/projects/{project}'
    assert client.patch(prefix, headers=headers[0], json={'name': name}).status_code == 200
    document = json.loads((BACKEND / 'examples/clients/cantilever-fea3d.json').read_text(encoding='utf-8'))
    document['model']['frames'][0]['endGeometry'] = dict(rigid_length_i=0.1, rigid_length_j=0.05)
    document['model']['loads'][0]['values'] = [-500 if workflow == 'instability' else -10, -1, 0, 0, 0, 0]
    document['model']['combinations'] = [dict(id=1, name='Double', method='Linear Add', cases=[dict(caseId=1, factor=2)])]
    if workflow == 'unsupported':
        document['model']['frames'][0]['formulation'] = 'timoshenko'
        # Explicit synthetic contract inputs, never solved or claimed as design properties.
        document['library']['sections'][0]['shear'] = dict(Ay=1000, Az=1200, unit='mm2',
            basis='effective_includes_shear_correction', source='Synthetic refusal fixture only')
    fixture = tmp_path / 'source.json'; fixture.write_text(json.dumps(document), encoding='utf-8')
    receipt, screenshot = tmp_path / 'browser.json', tmp_path / 'browser.png'
    token = headers[0]['Authorization'].removeprefix('Bearer ')
    env = {**os.environ, 'FEA_BROWSER_ORIGIN': origin, 'FEA_BROWSER_PROJECT': str(project),
        'FEA_BROWSER_PROJECT_NAME': name, 'FEA_BROWSER_TENANT': str(pipeline[3][0].tenant_id),
        'FEA_BROWSER_TOKEN': token, 'FEA_BROWSER_FIXTURE': str(fixture),
        'FEA_BROWSER_START_WORKER': str(start), 'FEA_BROWSER_RECEIPT': str(receipt),
        'FEA_BROWSER_SCREENSHOT': str(screenshot), 'FEA_BROWSER_WORKFLOW': workflow}
    server_thread.start(); worker_thread.start()
    try:
        until = time.monotonic() + 10
        while not server.started and server_thread.is_alive() and time.monotonic() < until:
            time.sleep(0.01)
        assert server.started
        result = subprocess.run(['node', str(BACKEND / 'scripts/browser_pdelta_acceptance.mjs')],
            env=env, capture_output=True, text=True, encoding='utf-8', timeout=240,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        evidence = json.loads(receipt.read_text(encoding='utf-8')) if receipt.exists() else {}
        assert result.returncode == 0, (result.stdout + result.stderr + str(evidence.get('error')) + str(errors)).replace(token, '[REDACTED]')
        assert evidence['status'] == 'passed' and not errors
        assert processed == ([] if workflow == 'unsupported' else [evidence['jobId']])
        area = math.pi * 0.1**2 / 4
        if workflow == 'instability':
            assert evidence['failureDisplay'] and evidence['diagnostic']['error_code'] == 'ADVANCED_INSTABILITY'
            with admin_engine.connect() as conn:
                assert not list(conn.scalars(select(ArtifactRow.id).where(
                    ArtifactRow.job_id == evidence['jobId'], ArtifactRow.state == 'published')))
        elif workflow == 'ordinary':
            assert evidence['axialI'] == pytest.approx(10000, rel=1e-10)
            assert evidence['comboAxialI'] == pytest.approx(20000, rel=1e-10)
            assert evidence['tipUX'] == pytest.approx(-10000 * 2.85 / (200e9 * area), rel=1e-10)
        revision = client.get(prefix + '/revisions/' + evidence['revisionId'], headers=headers[0])
        assert revision.status_code == 200
        assert revision.json()['canonical_model']['metadata']['p_delta_analysis']['case_ids'] == ['case:1', 'combination:1']
        if workflow == 'unsupported':
            elements = revision.json()['canonical_model']['elements']
            assert len(elements) == 1 and elements[0]['id'] == 'frame:1' and elements[0]['formulation'] == 'timoshenko'
            assert evidence['unsupportedLocated'] and evidence['originalModelPreserved']
        with admin_engine.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id == project, JobRow.kind == 'p_delta')) == (0 if workflow == 'unsupported' else 1)
            if workflow == 'unsupported':
                assert conn.scalar(select(func.count()).select_from(ArtifactRow).where(ArtifactRow.project_id == project)) == 0
            inventory(conn, app.state.artifacts.store.store_id, code='BACKUP_INVALID')
        evidence['noDuplicateJobs'] = True
        evidence['dispatcher'] = 'Refused before job admission' if workflow == 'unsupported' else 'Actual Worker.tick and OS-limited native child'
        if workflow == 'ordinary': evidence['analyticalTipUX'] = -10000 * 2.85 / (200e9 * area)
        receipt.write_text(json.dumps(evidence, indent=2), encoding='utf-8')
    finally:
        out = completion_evidence('R16') / workflow
        out.mkdir(parents=True, exist_ok=True)
        for source in [receipt, receipt.with_suffix('.txt'), screenshot,
                       screenshot.with_stem('browser-deformation'), screenshot.with_stem('browser-member')]:
            if source.is_file(): shutil.copy2(source, out / source.name)
        stop.set(); worker.shutdown.set(); worker_thread.join(timeout=65)
        server.should_exit = True; server_thread.join(timeout=5); listener.close()
        assert not worker_thread.is_alive() and not server_thread.is_alive()
