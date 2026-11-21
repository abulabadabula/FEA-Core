"""Bounded affected platform, contracts, preprocessing and shared-result regression."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parents[3]
out = Path(__file__).parent
targets = ["tests/contracts", "tests/security", "tests/unit", "tests/integration/artifacts",
           "tests/preprocessing", "tests/numerical/postprocessing/test_native_shared_static.py",
           "tests/numerical/postprocessing/test_native_combinations_quality.py",
           "tests/reliability/workers/test_process.py",
           "tests/reliability/workers/test_numerical.py::test_real_isolated_solve_and_provenance",
           "tests/reliability/workers/test_numerical.py::test_limits_and_context_cannot_carry_credentials",
           "tests/reliability/workers/test_numerical.py::test_frozen_model_tamper_fails_in_real_child"]
command = [sys.executable, "-m", "pytest", "-q", *targets, "--tb=short",
           "--junitxml=examples/native-completion/R24/regression.xml",
           "--native-report=examples/native-completion/R24/regression-native.json"]
start, timed_out = time.monotonic(), False
with (out / "regression.log").open("w", encoding="utf-8") as stream:
    process = subprocess.Popen(command, cwd=root, stdout=stream, stderr=subprocess.STDOUT,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    try:
        code = process.wait(timeout=600)
    except subprocess.TimeoutExpired:
        timed_out = True
        if os.name == "nt" and process.poll() is None:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
        elif process.poll() is None:
            process.kill()
        process.wait(timeout=30)
        code = 124
value = dict(command=command, targets=targets, timeout_seconds=600, timed_out=timed_out,
             exit_code=code, elapsed_seconds=time.monotonic() - start)
(out / "regression-runner.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
print(json.dumps(value))
print("\n".join((out / "regression.log").read_text(encoding="utf-8").splitlines()[-24:]))
raise SystemExit(code)

