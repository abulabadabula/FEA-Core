"""Twenty actual CPU-limited process trees, four at a time; original 0.4s CPU limit."""
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from fea_backend.domain.execution import ProcessLimits
from fea_backend.native_policy import imported_vendor_modules
from fea_backend.workers.monitor.process import run_process

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tests.reliability.workers.test_process import wait_dead

out = Path(__file__).parent
base = out / ("cpu-stress-" + uuid4().hex)
base.mkdir()
code = ("import subprocess,sys,time\nfrom pathlib import Path\n"
        "p=subprocess.Popen([sys.executable,'-I','-c','import time; time.sleep(60)'])\n"
        "Path('grandchild.pid').write_text(str(p.pid))\nwhile True: pass\n")
def one(index):
    directory = base / str(index)
    directory.mkdir()
    script = directory / "probe.py"
    script.write_text(code, encoding="utf-8")
    output = directory / "output"
    output.mkdir()
    limits = ProcessLimits(wall_seconds=10, cpu_seconds=0.4, memory_mib=128, grace_seconds=0.1)
    measured = run_process((sys.executable, "-I", str(script.resolve())), output, limits)
    wait_dead(measured.pid)
    marker = output / "grandchild.pid"
    child = int(marker.read_text()) if marker.exists() else None
    if child:
        wait_dead(child)
    value = dict(index=index, limits=limits.model_dump(mode="json"),
        measurements=measured.model_dump(mode="json"), grandchild_pid_recorded=child is not None,
        root_dead=True, grandchild_dead=child is not None,
        passed=measured.error_code == "CPU_TIME_LIMIT" and child is not None,
        script_sha256=hashlib.sha256(script.read_bytes()).hexdigest())
    (directory/"receipt.json").write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
    return value
with ThreadPoolExecutor(max_workers=4) as pool:
    values=list(pool.map(one,range(20)))
assert not imported_vendor_modules()
value=dict(status="passed" if all(v["passed"] for v in values) else "failed",
    concurrency=4, samples=20, original_cpu_limit_seconds=0.4, observations=values,
    vendor_modules_imported=[], runtime_python=sys.executable)
(out/"cpu-stress.json").write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
print(json.dumps(dict(status=value["status"],samples=20,concurrency=4,
                     failed=[v["index"] for v in values if not v["passed"]])))
raise SystemExit(int(value["status"] != "passed"))
