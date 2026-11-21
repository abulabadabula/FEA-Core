"""One bounded complete ordinary native-only round; PG/browser remain separate."""

import json
import os
import subprocess
import sys
from pathlib import Path

backend = Path(__file__).resolve().parents[4]
out = Path(__file__).parent
command = [sys.executable, "-m", "pytest", "-q", "--native-report", str(out / "ordinary-native.json"), "--junitxml", str(out / "ordinary.xml")]
environment = dict(os.environ, FEA_NATIVE_EVIDENCE_STEP="R11", FEA_NATIVE_EVIDENCE_RUN="S3", FEA_TEST_RUNTIME_PYTHON=str(backend / ".venv-native/Scripts/python.exe"))
assert not (out / "ordinary.log").exists()
with (out / "ordinary.log").open("x", encoding="utf-8") as stream:
    try:
        result = subprocess.run(command, cwd=backend, env=environment, stdout=stream, stderr=subprocess.STDOUT, timeout=1800)
        code = result.returncode
    except subprocess.TimeoutExpired:
        code = 124
(out / "ordinary-command.json").write_text(json.dumps(dict(command=command, timeout_seconds=1800, exit_code=code,
    evidence_step="R11", runtime_python=environment["FEA_TEST_RUNTIME_PYTHON"]), indent=2) + "\n", encoding="utf-8")
print("\n".join((out / "ordinary.log").read_text(encoding="utf-8").splitlines()[-65:]))
raise SystemExit(code)
