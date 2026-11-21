"""One complete current native ordinary profile; original individual case limits."""
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
out = Path(__file__).parent
name = sys.argv[1]
command = [sys.executable, "-m", "pytest", "--native-only", "-q", "--tb=short",
           "-p", "scripts.pytest_diagnostics", "--safe-traceback-seconds=30",
           "--junitxml=" + str(out / (name + ".xml")),
           "--native-report=" + str(out / (name + "-native.json"))]
state = None
if os.name == "nt":
    state = ctypes.WinDLL("kernel32", use_last_error=True).SetThreadExecutionState
    state.argtypes, state.restype = [ctypes.c_uint], ctypes.c_uint
    assert state(0x80000001)
started, timed_out = time.monotonic(), False
try:
    with (out / (name + ".log")).open("wb") as stream:
        process = subprocess.Popen(command, cwd=backend, stdout=stream, stderr=subprocess.STDOUT,
            env={**os.environ, "FEA_NATIVE_EVIDENCE_STEP":"R30", "OPENBLAS_NUM_THREADS":"1", "OMP_NUM_THREADS":"1"},
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            code = process.wait(timeout=1800)
        except subprocess.TimeoutExpired:
            timed_out = True
            if os.name == "nt":
                subprocess.run(["taskkill","/PID",str(process.pid),"/T","/F"],capture_output=True,check=False)
            else:
                process.kill()
            process.wait(timeout=30)
            code = 124
finally:
    if state:
        state(0x80000000)
value = dict(command=command, scope="complete current ordinary native profile; PG/browser separate",
    timeout_seconds=1800, individual_case_limits_changed=False,
    timed_out=timed_out, exit_code=code, elapsed_seconds=time.monotonic()-started)
(out/(name+"-runner.json")).write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
print(json.dumps(value))
print("\n".join((out/(name+".log")).read_text(encoding="utf-8",errors="replace").splitlines()[-18:]))
raise SystemExit(code)
