"""Built modal-history UI -> real API/PG/Worker/Windows child, with frozen geometry views."""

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
from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import ArtifactRow, JobRow
from fea_backend.infrastructure.db.history import PostgresHistoryPublisher
from fea_backend.workers.runner.history_task import HistoryRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r11_modal import (http as direct_http, modal_store as modal_store, jobs as jobs, pipeline as pipeline, registry as registry)
from tests.integration.db.test_web_workspace import TestOnlySPA

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]
BACKEND = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize('workflow', ['history'])
def test_saved_modal_history_actual_parent_curve_and_block_playback(direct_http, pipeline, jobs, admin_engine, tmp_path, workflow):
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
    worker.history_runner = HistoryRunner(jobs[1], app.state.jobs, app.state.artifacts,
        ModalQueries(app.state.results,app.state.artifacts), PostgresHistoryPublisher(jobs[1]), tmp_path / 'history-work', worker.shutdown)

    def work():
        try:
            while not stop.wait(0.05):
                if start.exists():
                    start.unlink()
                    value = worker.tick()
                    if value is None:
                        expired=worker.queue.reap()
                        raise AssertionError(f'No live completion; reaped {len(expired)} expired job(s)')
                    assert value is not None
                    if hasattr(value,'state'): assert value.state=='succeeded'
                    processed.append(str(value.job_id))
                    if len(processed)==2:return
        except BaseException as error:
            errors.append(getattr(error, 'code', type(error).__name__))

    worker_thread = threading.Thread(target=work, daemon=True)
    project = pipeline[3][0].project_id
    name = 'R15 synthetic modal history browser'
    prefix = f'/api/v1/projects/{project}'
    assert client.patch(prefix, headers=headers[0], json={'name': name}).status_code == 200
    document = json.loads((BACKEND / 'examples/clients/cantilever-fea3d.json').read_text(encoding='utf-8'))
    from tests.numerical.native3d.test_history_qualification import settings,scalar_reference
    definition=settings(3).model_dump(mode='json');definition['mass']['nodal'][0]['node_id']='node:2'
    definition['grid']['steps']=780
    definition_file=tmp_path/'definition.json';definition_file.write_text(json.dumps(definition),encoding='utf-8')
    fixture = tmp_path / 'source.json'; fixture.write_text(json.dumps(document), encoding='utf-8')
    receipt, screenshot = tmp_path / 'browser.json', tmp_path / 'browser.png'
    token = headers[0]['Authorization'].removeprefix('Bearer ')
    env = {**os.environ, 'FEA_BROWSER_ORIGIN': origin, 'FEA_BROWSER_PROJECT': str(project),
        'FEA_BROWSER_PROJECT_NAME': name, 'FEA_BROWSER_TENANT': str(pipeline[3][0].tenant_id),
        'FEA_BROWSER_TOKEN': token, 'FEA_BROWSER_FIXTURE': str(fixture),
        'FEA_BROWSER_DEFINITION': str(definition_file), 'FEA_BROWSER_START_WORKER': str(start), 'FEA_BROWSER_RECEIPT': str(receipt),
        'FEA_BROWSER_SCREENSHOT': str(screenshot), 'FEA_BROWSER_WORKFLOW': workflow}
    server_thread.start(); worker_thread.start()
    try:
        until = time.monotonic() + 10
        while not server.started and server_thread.is_alive() and time.monotonic() < until:
            time.sleep(0.01)
        assert server.started
        result = subprocess.run(['node', str(BACKEND / 'scripts/browser_history_acceptance.mjs')],
            env=env, capture_output=True, text=True, encoding='utf-8', timeout=240,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        evidence = json.loads(receipt.read_text(encoding='utf-8')) if receipt.exists() else {}
        assert result.returncode == 0, (result.stdout + result.stderr + str(evidence.get('error')) + str(errors)).replace(token, '[REDACTED]')
        assert evidence['status'] == 'passed' and not errors
        assert processed == [evidence['parentJobId'],evidence['jobId']]
        revision = client.get(prefix + '/revisions/' + evidence['revisionId'], headers=headers[0])
        assert revision.status_code == 200
        assert revision.json()['canonical_model']['metadata']['history_definitions'] == [evidence['settings']]
        assert evidence['undoJsonReload'] and evidence['playback'] and evidence['originalModelPreserved']
        from fea_backend.domain.inelastic3d import ModalHistorySettings
        expected=scalar_reference(ModalHistorySettings.model_validate(evidence['settings']),inertia=math.pi*.1**4/64)
        for page in [evidence['boundary'],evidence['played']]:
            for row in page['chunk']['samples']:
                assert row['time_s']==row['time_index']*.005
                assert row['values'][0]==pytest.approx(expected[row['time_index'],0],rel=1e-9,abs=1e-11)
        with admin_engine.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id == project, JobRow.kind == 'modal_history')) == 1
            assert conn.scalar(select(func.count()).select_from(ArtifactRow).where(ArtifactRow.job_id == evidence['jobId'], ArtifactRow.state == 'published')) == (0 if workflow == 'failure' else 1)
            inventory(conn, app.state.artifacts.store.store_id, code='BACKUP_INVALID')
        evidence['noDuplicateJobs'] = True
        evidence['dispatcher'] = 'Actual Worker.tick and OS-limited native saved-modal-history child'
        receipt.write_text(json.dumps(evidence, indent=2), encoding='utf-8')
    finally:
        out = completion_evidence('R15') / workflow
        out.mkdir(parents=True, exist_ok=True)
        for source in [receipt, receipt.with_suffix('.txt'), screenshot,
                       screenshot.with_stem('browser-curve')]:
            if source.is_file(): shutil.copy2(source, out / source.name)
        stop.set(); worker.shutdown.set(); worker_thread.join(timeout=65)
        server.should_exit = True; server_thread.join(timeout=5); listener.close()
        assert not worker_thread.is_alive() and not server_thread.is_alive()


