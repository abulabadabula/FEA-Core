"""Built hinge UI -> real API/PG/Worker/Windows child, with frozen geometry views."""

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
from fea_backend.infrastructure.db.material_static import PostgresMaterialStaticPublisher
from fea_backend.workers.runner.material_static_task import MaterialStaticRunner
from tests.evidence import completion_evidence
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http, direct_store as direct_store, jobs as jobs,
    pipeline as pipeline, registry as registry,
)
from tests.integration.db.test_web_workspace import TestOnlySPA

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]
BACKEND = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize('workflow', ['displacement', 'load', 'failure'])
def test_saved_hinge_curves_and_failure(direct_http, pipeline, jobs, admin_engine, tmp_path, workflow):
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
    worker.material_static_runner = MaterialStaticRunner(jobs[1], app.state.jobs, app.state.artifacts,
        PostgresMaterialStaticPublisher(jobs[1]), tmp_path / 'material-work', worker.shutdown)

    def work():
        try:
            while not stop.wait(0.05):
                if start.exists():
                    start.unlink()
                    value = worker.tick()
                    assert value is not None and value.state == ('failed' if workflow == 'failure' else 'succeeded')
                    processed.append(str(value.job_id))
                    return
        except BaseException as error:
            errors.append(getattr(error, 'code', type(error).__name__))

    worker_thread = threading.Thread(target=work, daemon=True)
    project = pipeline[3][0].project_id
    name = 'R18 synthetic hinge browser'
    prefix = f'/api/v1/projects/{project}'
    assert client.patch(prefix, headers=headers[0], json={'name': name}).status_code == 200
    document = json.loads((BACKEND / 'examples/clients/cantilever-fea3d.json').read_text(encoding='utf-8'))
    from fea_backend.domain.inelastic3d import StaticPathSettings
    from tests.integration.db.test_r18_material_static import definition as sourced
    from tests.numerical.native3d.test_hinge_qualification import hinge
    document['model']['loads'][0]['values'] = [0, 0.001, 0, 0, 0, 0]
    document['model']['combinations'] = [dict(id=1, name='Reverse', method='Linear Add', cases=[dict(caseId=1, factor=-1)])]
    h = {**hinge(), 'element_id': 'frame:1'}
    parameters = dict(id='hinge:path',case_id='combination:1' if workflow=='load' else 'case:1',
        control='load',targets=[100.0,400.0,0.0,-400.0],constitutive=dict(hinges=[h]))
    compliance = 27 / (3 * 200e9 * (math.pi * 0.1**4 / 64))
    if workflow=='displacement':
        document['model']['patterns'].append(dict(id=2,name='GRAVITY',type='Other',selfWeight=0))
        document['model']['loadCases'].append(dict(id=2,name='Gravity',type='Linear Static',patterns=[dict(patternId=2,factor=1)]))
        document['model']['loads'].append({**document['model']['loads'][0], 'id':2, 'patternId':2, 'values':[0,0,-0.1,0,0,0]})
        dy = (1000/3)*(compliance+9/1e7)
        da = compliance*((1000+.02*1e7*(.001-.0001))/3)+3*.001
        parameters.update(control='displacement',control_node='node:2',control_dof='UY',
            preload_case_id='case:2',preload_steps=2,targets=[0,dy,da,da-2*dy,-da,-da+2*dy,da])
    elif workflow=='failure': parameters.update(targets=[100.0,400.0],newton=dict(max_iterations=2))
    definition = sourced(StaticPathSettings.model_validate(parameters)).model_dump(mode='json')
    definition_file = tmp_path/'definition.json'; definition_file.write_text(json.dumps(definition),encoding='utf-8')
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
        result = subprocess.run(['node', str(BACKEND / 'scripts/browser_material_acceptance.mjs')],
            env=env, capture_output=True, text=True, encoding='utf-8', timeout=240,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        evidence = json.loads(receipt.read_text(encoding='utf-8')) if receipt.exists() else {}
        assert result.returncode == 0, (result.stdout + result.stderr + str(evidence.get('error')) + str(errors)).replace(token, '[REDACTED]')
        assert evidence['status'] == 'passed' and not errors
        assert processed == [evidence['jobId']]
        revision = client.get(prefix + '/revisions/' + evidence['revisionId'], headers=headers[0])
        assert revision.status_code == 200
        assert revision.json()['canonical_model']['metadata']['material_static_path'] == evidence['settings']
        assert evidence['undoRedoAndJson'] and evidence['projectReload'] and evidence['originalModelPreserved']
        if workflow != 'failure':
            rows=evidence['path']['rows']
            assert evidence['curveAndExactValues']
            assert len(rows)==(9 if workflow=='displacement' else 4)
            for row in rows:
                sign = -1 if workflow=='load' else 1
                assert row['base_wrench_global_origin'][1] == pytest.approx(-sign*row['load_factor'],abs=1e-7)
                if workflow=='displacement':
                    assert row['base_wrench_global_origin'][2] == pytest.approx(100*(row['target'] if row['phase']=='preload' else 1),abs=1e-7)
            if workflow=='displacement':
                path=[r for r in rows if r['phase']=='path']
                closed=path[-5:]
                work=sum(.5*(a['load_factor']+b['load_factor'])*(b['monitor_displacement']-a['monitor_displacement']) for a,b in zip(closed,closed[1:]))
                assert work==pytest.approx(3.528,rel=1e-8)
                evidence['independentClosedCycleWorkJ']=work
            else:
                for row,force in zip(rows[:2],[-100,-400],strict=True):
                    theta=abs(force)*3/1e7 if abs(force)*3<=1000 else .0001+(abs(force)*3-1000)/(1e7*.02)
                    assert row['monitor_displacement']==pytest.approx(-(abs(force)*compliance+3*theta),rel=1e-9)
            final=rows[-1]
            dof=next(r for r in evidence['dofs']['rows'] if r['node_id']=='node:2' and r['dof']=='UY')
            assert dof['displacement']==final['monitor_displacement']
            assert abs(evidence['hinges']['rows'][0]['moment'])==pytest.approx(abs(final['load_factor']*3),abs=1e-6)
        else:
            assert evidence['diagnostic']['hinge_ids']==['hinge:RZ']
            assert evidence['sourceInspected'] and evidence['safeSourceInspection']
        with admin_engine.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(JobRow).where(JobRow.project_id == project, JobRow.kind == 'material_static')) == 1
            assert conn.scalar(select(func.count()).select_from(ArtifactRow).where(ArtifactRow.project_id == project, ArtifactRow.state == 'published')) == (0 if workflow == 'failure' else 1)
            inventory(conn, app.state.artifacts.store.store_id, code='BACKUP_INVALID')
        evidence['noDuplicateJobs'] = True
        evidence['dispatcher'] = 'Actual Worker.tick and OS-limited native material-static child'
        receipt.write_text(json.dumps(evidence, indent=2), encoding='utf-8')
    finally:
        out = completion_evidence('R18') / workflow
        out.mkdir(parents=True, exist_ok=True)
        for source in [receipt, receipt.with_suffix('.txt'), screenshot,
                       screenshot.with_stem('browser-curve'), screenshot.with_stem('browser-failure')]:
            if source.is_file(): shutil.copy2(source, out / source.name)
        stop.set(); worker.shutdown.set(); worker_thread.join(timeout=65)
        server.should_exit = True; server_thread.join(timeout=5); listener.close()
        assert not worker_thread.is_alive() and not server_thread.is_alive()


