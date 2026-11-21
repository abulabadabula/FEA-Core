"""Policy checks never import or execute an external finite-element engine."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from fea_backend.native_policy import NativeOnlyFinder, imported_vendor_modules, install
from fea_backend.solvers.registry import production_registry


def test_native_policy_is_idempotent_and_legacy_engines_are_not_registered():
    install()
    install()
    assert sum(isinstance(finder, NativeOnlyFinder) for finder in sys.meta_path) == 1
    assert production_registry(("pynite-3d", "FEMaster")).available() == ()
    assert imported_vendor_modules() == ()


@pytest.mark.parametrize("name", ["Pynite", "Pynite.FEModel3D", "pynitefea", "FEMaster"])
def test_guard_rejects_before_module_code_executes(tmp_path, name):
    # A synthetic module is deliberately discoverable; the guard must win first.
    (tmp_path / (name.split(".")[0] + ".py")).write_text(
        "raise AssertionError('Forbidden module code executed')\n", encoding="utf-8"
    )
    code = """
import importlib, json, sys
from fea_backend.native_policy import imported_vendor_modules
sys.path.insert(0, sys.argv[1])
try:
    importlib.import_module(sys.argv[2])
except ModuleNotFoundError as error:
    assert 'NATIVE_ONLY_POLICY' in str(error)
else:
    raise AssertionError('Policy did not reject import')
print(json.dumps(imported_vendor_modules()))
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", code, str(tmp_path), name],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout) == []


def test_historical_adapter_source_stays_byte_identical():
    root = Path(__file__).resolve().parents[2]
    from hashlib import sha256

    baseline = json.loads((root / "examples/native-completion/R01/baseline.json").read_bytes())
    for name, expected in baseline["legacy_adapter_sha256"].items():
        assert sha256((root.parent / name).read_bytes()).hexdigest() == expected
