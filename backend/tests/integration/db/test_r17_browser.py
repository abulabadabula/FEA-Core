"""Built axial UI -> real API/PG/Worker/Windows child, with frozen geometry views."""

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
from fea_backend.infrastructure.db.unilateral import PostgresAxialPublisher
from fea_backend.workers.runner.unilateral_task import AxialRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.integration.db.test_web_workspace import TestOnlySPA

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]
BACKEND = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize('workflow', ['success', 'mechanism'])
def test_saved_axial_states_and_failure(direct_http, pipeline, jobs, admin_engine, tmp_path, workflow):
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
    worker.axial_runner = AxialRunner(jobs[1], app.state.jobs, app.state.artifacts,
        PostgresAxialPublisher(jobs[1]), tmp_path / 'axial-work', worker.shutdown)

    def work():
        try:
            while not stop.wait(0.05):
                if start.exists():
                    start.unlink()
                    value = worker.tick()
                    assert value is not None and value.state == ('failed' if workflow == 'mechanism' else 'succeeded')
                    processed.append(str(value.job_id))
                    return
        except BaseException as error:
            errors.append(getattr(error, 'code', type(error).__name__))

    worker_thread = threading.Thread(target=work, daemon=True)
    project = pipeline[3][0].project_id
    name = 'R17 synthetic axial browser'
    prefix = f'/api/v1/projects/{project}'
    assert client.patch(prefix, headers=headers[0], json={'name': name}).status_code == 200
    document = json.loads((BACKEND / 'examples/clients/cantilever-fea3d.json').read_text(encoding='utf-8'))
    document['model']['nodes'][1]['restraints'] = ['UY', 'UZ', 'RX', 'RY', 'RZ']
    document['model']['loads'][0]['values'] = [-10, 0, 0, 0, 0, 0]
    document['model']['combinations'] = [dict(id=1, name='Reverse', method='Linear Add', cases=[dict(caseId=1, factor=-1)])]
    if workflow == 'success':
        document['model']['frames'].append({**document['model']['frames'][0], 'id': 2})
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
        result = subprocess.run(['node', str(BACKEND / 'scripts/browser_axial_acceptance.mjs')],
            env=env, capture_output=True, text=True, encoding='utf-8', timeout=240,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        evidence = json.loads(receipt.read_text(encoding='utf-8')) if receipt.exists() else {}
        assert result.returncode == 0, (result.stdout + result.stderr + str(evidence.get('error')) + str(errors)).replace(token, '[REDACTED]')
        assert evidence['status'] == 'passed' and not errors
        assert processed == [evidence['jobId']]
        revision = client.get(prefix + '/revisions/' + evidence['revisionId'], headers=headers[0])
        assert revision.status_code == 200
        assert revision.json()['canonical_model']['metadata']['unilateral_analysis'] == evidence['settings']
        assert evidence['undoRedoAndJson'] and evidence['projectReload'] and evidence['originalModelPreserved']
        if workflow == 'success':
            area = math.pi * 0.1**2 / 4
            assert evidence['tipUX'] == pytest.approx(-10000 * 3 / (200e9 * area), rel=1e-10)
            assert evidence['reverseTipUX'] == pytest.approx(10000 * 3 / (200e9 * area), rel=1e-10)
            assert evidence['axialForce'] == pytest.approx(-10000, rel=1e-10)
        else:
            assert evidence['diagnostic']['inactive_member_ids'] == ['frame:1']
            assert evidence['sourceInspected']
        with admin_engine.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id == project, JobRow.kind == 'unilateral_axial')) == 1
            assert conn.scalar(select(func.count()).select_from(ArtifactRow).where(ArtifactRow.project_id == project, ArtifactRow.state == 'published')) == (1 if workflow == 'success' else 0)
            inventory(conn, app.state.artifacts.store.store_id, code='BACKUP_INVALID')
        evidence['noDuplicateJobs'] = True
        evidence['dispatcher'] = 'Actual Worker.tick and OS-limited native axial child'
        receipt.write_text(json.dumps(evidence, indent=2), encoding='utf-8')
    finally:
        out = completion_evidence('R17') / workflow
        out.mkdir(parents=True, exist_ok=True)
        for source in [receipt, receipt.with_suffix('.txt'), screenshot,
                       screenshot.with_stem('browser-deformation'), screenshot.with_stem('browser-member')]:
            if source.is_file(): shutil.copy2(source, out / source.name)
        stop.set(); worker.shutdown.set(); worker_thread.join(timeout=65)
        server.should_exit = True; server_thread.join(timeout=5); listener.close()
        assert not worker_thread.is_alive() and not server_thread.is_alive()
