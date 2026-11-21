"""Reproduce the historical three-profile parallel load with bounded real PG runs."""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
out = Path(__file__).parent
targets = ("test_surface_behaviors_production.py", "test_mitc4_production.py",
           "test_native3d_production.py")
round_name = sys.argv[1]
no_timer = "--no-periodic-traceback" in sys.argv
def one(target):
    log = out / ("concurrent-" + round_name + "-" + target.removesuffix(".py") + ".log")
    command = [sys.executable, "scripts/run_postgres_tests.py", "--timeout-seconds", "300",
               "--test-path", "tests/integration/db/" + target]
    if no_timer:
        command.append("--no-periodic-traceback")
    started = time.monotonic()
    with log.open("wb") as stream:
        process = subprocess.run(command, cwd=backend, env={**os.environ,
            "FEA_NATIVE_EVIDENCE_STEP": "R23", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"},
            stdout=stream, stderr=subprocess.STDOUT, timeout=380,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return dict(target=target, command=command, exit_code=process.returncode,
                elapsed_seconds=time.monotonic()-started, log=log.name)
with ThreadPoolExecutor(max_workers=3) as pool:
    values = list(pool.map(one, targets))
(out / ("concurrent-" + round_name + ".json")).write_text(json.dumps(values, indent=2)+"\n", encoding="utf-8")
print(json.dumps(values))
raise SystemExit(int(any(item["exit_code"] != 0 for item in values)))
