import subprocess
import sys


def test_absent_s3_sdk_fails_explicitly_without_import_time_storage_io(tmp_path):
    code = """
import builtins,sys
from pathlib import Path
original=builtins.__import__
def guarded(name,*args,**kwargs):
    if name.split('.')[0] in {'boto3','botocore'}:
        raise ModuleNotFoundError('TEST ONLY optional SDK absent')
    return original(name,*args,**kwargs)
builtins.__import__=guarded
from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.factory import artifact_store
root=Path(sys.argv[1])/'never-created'
config=Settings(database_url=None,data_dir=root,artifact_backend='s3',
    artifact_s3_bucket='test-only-private',artifact_s3_region='us-east-1')
create_app(config)
assert not root.exists()
try:
    artifact_store(config)
except BackendError as error:
    assert error.code=='ARTIFACT_BACKEND_UNAVAILABLE'
else:
    raise AssertionError('Missing SDK silently accepted')
print('explicit optional SDK boundary verified')
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "explicit optional SDK boundary verified"
