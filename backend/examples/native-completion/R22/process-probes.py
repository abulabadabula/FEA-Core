"""Actual bounded Windows processes; save measured failures, never fabricate FE values."""
import ctypes as C
import hashlib
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes as W
from pathlib import Path
from uuid import uuid4

from fea_backend.domain.execution import ProcessLimits
from fea_backend.native_policy import imported_vendor_modules
from fea_backend.workers.monitor.process import child_environment, run_process

out = Path(__file__).resolve().parent / "process"
out.mkdir(exist_ok=True)
receipts = []


def alive(pid):
    k = C.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes, k.OpenProcess.restype = [W.DWORD, W.BOOL, W.DWORD], W.HANDLE
    k.WaitForSingleObject.argtypes, k.WaitForSingleObject.restype = [W.HANDLE, W.DWORD], W.DWORD
    k.CloseHandle.argtypes = [W.HANDLE]
    handle = k.OpenProcess(0x100000, False, pid)
    if not handle:
        return False
    try:
        return k.WaitForSingleObject(handle, 0) == 0x102
    finally:
        k.CloseHandle(handle)


def dead(pid):
    end = time.monotonic() + 10
    while alive(pid) and time.monotonic() < end:
        time.sleep(.02)
    assert not alive(pid), pid


os.environ["FEA_DATABASE_URL"] = "R22_TEST_ONLY_MUST_NOT_CROSS_BOUNDARY"
tree = ("import subprocess,sys,time,os\nfrom pathlib import Path\n"
        "p=subprocess.Popen([sys.executable,'-I','-c','import time;time.sleep(60)'])\n"
        "Path('grandchild.pid').write_text(str(p.pid))\n")
cases = {
    "WALL_TIME_LIMIT": tree + "time.sleep(60)\n",
    "CPU_TIME_LIMIT": tree + "while True: pass\n",
    "OUTPUT_LIMIT": tree + "while True: print('x'*8192,flush=True)\n",
    "PROCESS_CRASH": tree + "os._exit(37)\n",
    "CANCELLED": tree + "time.sleep(60)\n",
    "OUT_OF_MEMORY": "a=[]\nwhile True:a.append(bytearray(1024*1024))\n",
    "allocation_denial": ("from pathlib import Path\na=[]\ntry:\n"
        " while len(a)<128:a.append(bytearray(1024*1024))\n"
        "except MemoryError:Path('blocked.json').write_text(str(len(a)))\n"),
    "environment": "import os,json\nfrom pathlib import Path\nPath('env.json').write_text(json.dumps(dict(os.environ)))\n",
}
for name, code in cases.items():
    directory = out / (name.lower() + "-" + uuid4().hex)
    directory.mkdir()
    script = directory / "probe.py"
    script.write_text(code, encoding="utf-8")
    output = directory / "output"
    output.mkdir()
    limits = ProcessLimits(wall_seconds=.8 if name == "WALL_TIME_LIMIT" else 10,
        cpu_seconds=.4 if name == "CPU_TIME_LIMIT" else 8,
        memory_mib=64 if name in {"OUT_OF_MEMORY", "allocation_denial"} else 128,
        grace_seconds=.1)
    measured = run_process((sys.executable, "-I", str(script)), output, limits,
        cancel=lambda: name == "CANCELLED" and (output / "grandchild.pid").exists())
    record = dict(case=name, expected=name if name.isupper() else None,
        limits=limits.model_dump(mode="json"), measurements=measured.model_dump(mode="json"),
        script_sha256=hashlib.sha256(script.read_bytes()).hexdigest())
    (directory / "receipt.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    assert measured.error_code == record["expected"], record
    dead(measured.pid)
    if (output / "grandchild.pid").exists():
        dead(int((output / "grandchild.pid").read_text()))
        record["grandchild_dead"] = True
    if name == "allocation_denial":
        count = int((output / "blocked.json").read_text())
        assert 0 < count < 64
        record["successful_mib_allocations"] = count
    if name == "environment":
        env = json.loads((output / "env.json").read_text())
        assert "FEA_DATABASE_URL" not in env and "PYTHONPATH" not in env and "PATH" not in env
        assert env["OPENBLAS_NUM_THREADS"] == "1"
        record["child_environment_keys"] = sorted(env)
    record["root_dead"] = True
    receipts.append(record)

# No Python cleanup runs in the killed supervisor; OS handle lifetime owns the tree.
directory = out / ("supervisor-death-" + uuid4().hex)
directory.mkdir()
supervisor = directory / "supervisor.py"
supervisor.write_text(
    "import sys,time\nfrom pathlib import Path\n"
    "from fea_backend.infrastructure.processes.windows import WindowsJob\n"
    "from fea_backend.workers.monitor.process import child_environment\n"
    "code=" + repr(tree + "time.sleep(60)\n") + "\n"
    "p=WindowsJob((sys.executable,'-I','-c',code),Path.cwd(),child_environment(Path.cwd(),1),128*1048576,30)\n"
    "Path('child.pid').write_text(str(p.pid))\ntime.sleep(60)\n", encoding="utf-8")
process = subprocess.Popen([sys.executable, "-I", str(supervisor)], cwd=directory,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
try:
    end = time.monotonic() + 10
    while not (directory / "grandchild.pid").exists() and time.monotonic() < end:
        assert process.poll() is None
        time.sleep(.02)
    child, grandchild = (int((directory / name).read_text()) for name in ("child.pid", "grandchild.pid"))
    assert alive(child) and alive(grandchild)
    process.kill(); process.wait(timeout=10)
    dead(child); dead(grandchild)
    receipts.append(dict(case="supervisor_death", child_dead=True, grandchild_dead=True))
finally:
    if process.poll() is None:
        process.kill()
    process.wait(timeout=10)
assert not imported_vendor_modules()
print(json.dumps(dict(status="passed", python=sys.executable, cases=receipts,
                      vendor_modules_imported=list(imported_vendor_modules())), indent=2))
