"""One bounded complete ordinary native-only round; PG/browser remain separate."""

import json
import os
import subprocess
import sys
from pathlib import Path

backend = Path(__file__).resolve().parents[4]
out = Path(__file__).parent
command = [sys.executable, "-m", "pytest", "-q", "--native-report", str(out / "ordinary-release-native.json"), "--junitxml", str(out / "ordinary-release.xml")]
environment = dict(os.environ, FEA_NATIVE_EVIDENCE_STEP="R12", FEA_NATIVE_EVIDENCE_RUN="S3", FEA_TEST_RUNTIME_PYTHON=str(backend / ".venv-native/Scripts/python.exe"))
assert not (out / "ordinary-release.log").exists()
with (out / "ordinary-release.log").open("x", encoding="utf-8") as stream:
    try:
        result = subprocess.run(command, cwd=backend, env=environment, stdout=stream, stderr=subprocess.STDOUT, timeout=1800)
        code = result.returncode
    except subprocess.TimeoutExpired:
        code = 124
(out / "ordinary-release-command.json").write_text(json.dumps(dict(command=command, timeout_seconds=1800, exit_code=code,
    evidence_step="R12", runtime_python=environment["FEA_TEST_RUNTIME_PYTHON"]), indent=2) + "\n", encoding="utf-8")
print("\n".join((out / "ordinary-release.log").read_text(encoding="utf-8").splitlines()[-65:]))
raise SystemExit(code)
