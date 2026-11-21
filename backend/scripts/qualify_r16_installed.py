"""Run only with a fresh noneditable interpreter and -I against owned test databases."""

import argparse
import hashlib
import io
import json
import sys
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from uuid import UUID


def audit(workspace, wheel, expected):
    import fea_backend
    from alembic.script import ScriptDirectory
    from fea_backend.infrastructure.db.migrate import migration_config
    from fea_backend.solvers.native.advanced3d.common import source_hash
    package = Path(fea_backend.__file__).resolve().parent
    assert package == Path(sys.prefix).resolve() / 'Lib/site-packages/fea_backend'
    assert source_hash() == expected
    source = workspace / 'backend/src/fea_backend'
    files = {p.relative_to(source).as_posix(): p.read_bytes() for p in source.rglob('*.py')}
    assert {p.relative_to(package).as_posix() for p in package.rglob('*.py') if '_migrations' not in p.parts} == set(files)
    migrations = workspace / 'backend/migrations'
    files.update({'_migrations/' + p.relative_to(migrations).as_posix(): p.read_bytes() for p in migrations.rglob('*.py')})
    files['_migrations/alembic.ini'] = (workspace / 'backend/alembic.ini').read_bytes()
    files['_migrations/script.py.mako'] = (migrations / 'script.py.mako').read_bytes()
    with zipfile.ZipFile(wheel) as archive:
        for name, data in files.items():
            assert archive.read('fea_backend/' + name) == data == (package / name).read_bytes()
    config = migration_config()
    assert Path(config.get_main_option('script_location')).resolve().is_relative_to(package / '_migrations')
    assert ScriptDirectory.from_config(config).get_current_head() == '0025_pdelta_diagnostics'
    assert not list(package.parent.glob('*.egg-link'))
    direct = json.loads((package.parent / 'fea_backend-0.1.0.dist-info/direct_url.json').read_text())
    assert not direct.get('dir_info', {}).get('editable', False)
    return dict(package=str(package), python=sys.executable, runtime_source_hash=expected,
        wheel_checksum='sha256:' + hashlib.sha256(wheel.read_bytes()).hexdigest(),
        audited_files=len(files), packaged_migration_head='0025_pdelta_diagnostics')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--wheel', type=Path, required=True)
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--action', choices=['worker', 'restore'], required=True)
    args = parser.parse_args()
    from fea_backend.native_policy import install, imported_vendor_modules
    install()
    evidence = audit(args.workspace.resolve(), args.wheel.resolve(), args.expected_source)
    config = json.loads(args.config.read_text(encoding='utf-8'))
    from fea_backend.infrastructure.backup.common import local_url
    from fea_backend.config import Settings
    assert local_url(config['source_url']).database.startswith('fea_test_')
    if args.action == 'worker':
        from fea_backend.cli import main as cli
        records = []
        for _ in range(config['ticks']):
            output = io.StringIO()
            with redirect_stdout(output): code = cli(['worker', '--once', '--env-file', config['env_file']])
            assert code == 0
            value = json.loads(output.getvalue())
            assert value['status'] == 'processed'
            records.append(value)
        evidence['worker_cli_records'] = records
    else:
        from fastapi.testclient import TestClient
        from fea_backend.api.app import create_app
        from fea_backend.infrastructure.backup.common import checksum
        from fea_backend.infrastructure.backup.snapshot import backup, inspect_backup
        from fea_backend.infrastructure.backup.restore import restore
        from fea_backend.infrastructure.db.engine import make_engine
        from fea_backend.workers.__main__ import run
        assert local_url(config['target_url']).database.startswith('fea_test_recovery_')
        archive, destination = Path(config['archive']), Path(config['destination'])
        source_settings = Settings(_env_file=None, **config['settings'])
        engine = make_engine(config['source_url'], pool_size=1, max_overflow=0)
        try: saved = backup(engine, config['source_url'], source_settings, archive, Path(config['pg_bin']))
        finally: engine.dispose()
        manifest = inspect_backup(archive)
        assert manifest.schema_revision == '0025_pdelta_diagnostics' and manifest.references is not None
        before_hash = checksum(archive / 'manifest.json')
        restored = restore(config['target_url'], archive, destination, UUID(config['credential_id']), Path(config['pg_bin']))
        assert restored['references'] == manifest.references.model_dump(mode='json')
        assert before_hash == checksum(archive / 'manifest.json')
        credential = json.loads((destination / 'credential.json').read_text(encoding='utf-8'))
        settings = Settings(_env_file=destination / '.env')
        headers = {'Authorization': 'Bearer ' + credential['token']}
        with TestClient(create_app(settings), base_url='http://127.0.0.1') as client:
            assert client.get('/api/v1/auth/me', headers={'Authorization': 'Bearer ' + config['old_token']}).status_code == 401
            prefix = config['prefix']
            for expected in config['readbacks']:
                endpoint = prefix + f"/pdelta-jobs/{expected['job_id']}"
                status = client.get(endpoint, headers=headers)
                assert status.status_code == 200 and status.json() == expected['status']
                for query in expected['queries']:
                    response = client.post(endpoint + '/' + query['route'], headers=headers, json=query['body'])
                    assert response.status_code == 200 and response.json() == query['expected']
            pending = prefix + '/pdelta-jobs/' + config['pending_id']
            assert client.get(pending, headers=headers).json()['job']['state'] == 'queued'
            output = io.StringIO()
            with redirect_stdout(output): run(settings, once=True)
            assert json.loads(output.getvalue())['status'] == 'idle'
            status = client.get(pending, headers=headers).json()
            assert status['job']['state'] == 'cancelled' and status['job']['error_code'] == 'AUTHORIZATION_REVOKED'
            assert status['job']['attempt_count'] == 0 and status['job']['reserved_ms'] == 0
            assert status.get('output') is None and status.get('diagnostic') is None
            # New credentials must be able to create a new scope and attempt;
            # the restored task's captured old authority is never reused.
            reference = next(r for r in config['readbacks'] if r['status']['job']['state'] == 'succeeded')
            source = reference['status']['source']
            request = dict(analysis=dict(kind='linear_static', case_ids=source['settings']['case_ids'],
                output_fields=['nodal_translation', 'support_force', 'member_force'],
                wall_time_seconds=60, memory_mib=512), settings=dict(compiler=dict(constraint_policy='spatial_rigid_3d')))
            response = client.post(prefix + '/analysis-plans', headers=headers,
                json=dict(revision_id=source['revision_id'], request=request))
            assert response.status_code == 201, response.text
            plan_url = prefix + '/analysis-plans/' + response.json()['plan']['plan_id']
            response = client.post(plan_url + '/pdelta-review', headers=headers,
                json=dict(settings=source['settings'], wall_time_seconds=source['wall_time_seconds'], memory_mib=source['memory_mib']))
            assert response.status_code == 200 and response.json()['task'] is not None, response.text
            review = response.json()
            from uuid import uuid4
            body = dict(task=review['task'], expected_review_hash=review['review_hash'])
            assert client.post(plan_url + '/pdelta-jobs', headers={'Authorization': 'Bearer ' + config['old_token'],
                'Idempotency-Key': 'restored-old-' + uuid4().hex}, json=body).status_code == 401
            response = client.post(plan_url + '/pdelta-jobs', headers={**headers,
                'Idempotency-Key': 'restored-fresh-' + uuid4().hex}, json=body)
            assert response.status_code == 202, response.text
            fresh_job = response.json()['job']['job_id']
            output = io.StringIO()
            with redirect_stdout(output): run(settings, once=True)
            assert json.loads(output.getvalue()) == dict(status='processed', job_id=fresh_job)
            endpoint = prefix + '/pdelta-jobs/' + fresh_job
            current = client.get(endpoint, headers=headers).json()
            assert current['job']['state'] == 'succeeded', current
            assert current['job']['attempt_count'] == 1 and current['job']['reserved_ms'] == 0
            assert current['output']['receipt_hash'] == reference['status']['output']['receipt_hash']
            for query in reference['queries']:
                response = client.post(endpoint + '/' + query['route'], headers=headers, json=query['body'])
                assert response.status_code == 200, response.text
                assert {k:v for k,v in response.json().items() if k != 'job_id'} == {k:v for k,v in query['expected'].items() if k != 'job_id'}
            assert checksum(archive / 'manifest.json') == before_hash
        evidence.update(backup_objects=saved['objects'], restore_objects=restored['objects'],
            manifest_references=manifest.references.model_dump(mode='json'), archive_unchanged=True,
            exact_job_readbacks=len(config['readbacks']), old_credentials_rejected=True,
            queued_old_authority_cancelled_without_attempt=True, fresh_authority_reanalysis=True,
            fresh_job_id=fresh_job, fresh_receipt_hash=current['output']['receipt_hash'],
            fresh_signed_queries_exact=len(reference['queries']))
    assert not imported_vendor_modules()
    evidence.update(status='passed', action=args.action, vendor_modules_imported=imported_vendor_modules())
    with args.output.open('x', encoding='utf-8') as stream: json.dump(evidence, stream, indent=2)
    return 0


if __name__ == '__main__': raise SystemExit(main())
