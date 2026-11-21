"""Run one selected check with a fresh immutable log and explicit evidence namespace."""

import json
import os
import subprocess
import sys
from pathlib import Path

out = Path(__file__).resolve().parent
backend = out.parents[3]
root = backend.parent
phase = sys.argv[1]
targets = {
    "mass": "tests/integration/db/test_r12_mass_browser.py::test_r12_mass_policy_trace_and_reference_browser[tip]",
    "mesh": "tests/integration/db/test_r12_compiled_browser.py::test_r12_compiled_geometry_browser[mesh]",
    "recovery": ["tests/integration/db/test_r11_recovery.py", "tests/integration/db/test_r11_mesh.py::test_generated_shell_modal_freezes_mesh_and_mass[wall-piers]"],
    "static": "tests/integration/db/test_r09_browser.py::test_r09_real_static_viewer_probes_cancel_history_and_revocation[building]",
}
env = dict(os.environ,
    PYTHONUTF8="1", FEA_NATIVE_EVIDENCE_STEP="R12", FEA_NATIVE_EVIDENCE_RUN="S3",
    FEA_TEST_RUNTIME_PYTHON=str(backend / ".venv-native/Scripts/python.exe"),
    VITE_FEA_PROFILE="local", VITE_FEA_API_URL="",
    FEA_BROWSER_MODULE="C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright",
    FEA_BROWSER_EXECUTABLE="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
)
if phase == "web":
    logname = "frontend-final.log"
    command = ["npm.cmd", "run", "check:native"]
    cwd = root / "frontend"
    timeout = 300
else:
    browser = phase != "recovery"
    logname = f"browser-{phase}-final.log" if browser else "pg-recovery-current.log"
    command = [sys.executable, str(backend / "scripts/run_postgres_tests.py"),
               *[part for target in (targets[phase] if isinstance(targets[phase], list) else [targets[phase]]) for part in ("--test-path", target)], "--timeout-seconds", "600" if browser else "300",
               "--no-periodic-traceback", *(["--run-browser"] if browser else [])]
    cwd = root
    timeout = 720 if browser else 420
assert not (out / logname).exists()
with (out / logname).open("x", encoding="utf-8") as stream:
    result = subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT,
                            timeout=timeout)
(out / f"command-{phase}.json").write_text(json.dumps(dict(
    command=command, cwd=str(cwd), exit_code=result.returncode,
    evidence_step="R12", evidence_run="S3", timeout_seconds=timeout,
), indent=2) + "\n", encoding="utf-8")
print("\n".join((out / logname).read_text(encoding="utf-8").splitlines()[-24:]))
raise SystemExit(result.returncode)
