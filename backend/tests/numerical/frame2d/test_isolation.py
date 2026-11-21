"""A real numerical solve must work without importing any service infrastructure."""

import json
import os
import subprocess
import sys
from pathlib import Path


def test_real_solve_in_process_with_database_web_and_network_access_blocked(cantilever):
    script = """
import importlib.abc
import json
import math
import socket
import sys
from uuid import UUID

class RejectInfrastructure(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'fastapi', 'sqlalchemy', 'psycopg', 'sqlite3', 'openai'}:
            raise AssertionError('Infrastructure import in numerical execution: ' + fullname)
        return None

def reject_network(*args, **kwargs):
    raise AssertionError('Network access in numerical execution')

sys.meta_path.insert(0, RejectInfrastructure())
socket.create_connection = reject_network
socket.socket.connect = reject_network

from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.kernel import solve

model = CanonicalModel.model_validate(json.load(sys.stdin))
compiled = compile_model(model, CompileRequest(
    revision_id=UUID('00000000-0000-0000-0000-000000000009'), revision_hash=content_hash(model)))
assert compiled.model is not None, compiled.report.issues
result = solve(compiled.model)
tip = compiled.model.dofs.index(('node:2', 'UY'))
expected = -1000.0 * 3.0**3 / (3.0 * 200e9 * 8.33e-6)
assert math.isclose(float(result.displacements[tip, 0]), expected, rel_tol=2e-11)
print('isolated real solve passed')
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[3] / "src")
    completed = subprocess.run(
        [sys.executable, "-c", script],
        input=json.dumps(cantilever),
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
        env=env,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout.strip() == "isolated real solve passed"
