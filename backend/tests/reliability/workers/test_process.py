"""Actual OS processes, including grandchildren and abrupt supervisor death."""

import ctypes as C
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes as W

import pytest

from fea_backend.domain.execution import ProcessLimits
from fea_backend.errors import BackendError
from fea_backend.workers.monitor.process import child_environment, run_process

pytestmark = pytest.mark.windows_process


def limits(**changes):
    return ProcessLimits.model_validate(
        {
            "wall_seconds": 10.0,
            "cpu_seconds": 8.0,
            "memory_mib": 128,
            "grace_seconds": 0.1,
            **changes,
        }
    )


def command(tmp_path, code):
    script = tmp_path / "probe.py"
    script.write_text(code, encoding="utf-8")
    output = tmp_path / "output"
    output.mkdir()
    return (sys.executable, "-I", str(script)), output


def alive(pid):
    k = C.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes, k.OpenProcess.restype = [W.DWORD, W.BOOL, W.DWORD], W.HANDLE
    k.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
    k.CloseHandle.argtypes = [W.HANDLE]
    handle = k.OpenProcess(0x100000, False, pid)
    if not handle:
        return False
    try:
        return k.WaitForSingleObject(handle, 0) == 0x102
    finally:
        k.CloseHandle(handle)


def wait_dead(pid):
    until = time.monotonic() + 10
    while alive(pid) and time.monotonic() < until:
        time.sleep(0.02)
    assert not alive(pid)


def test_environment_is_allowlisted(tmp_path, monkeypatch):
    for key in (
        "FEA_DATABASE_URL",
        "FEA_WORKER_DATABASE_URL",
        "AWS_SECRET_ACCESS_KEY",
        "OPENAI_API_KEY",
        "PYTHONPATH",
        "PATH",
        "HOME",
        "USERPROFILE",
    ):
        monkeypatch.setenv(key, "test-only-must-not-cross-boundary")
    environment = child_environment(tmp_path, 2)
    assert set(environment) <= {
        "SystemRoot",
        "WINDIR",
        "TEMP",
        "TMP",
        "MPLCONFIGDIR",
        "MPLBACKEND",
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "BLIS_NUM_THREADS",
        "OMP_THREAD_LIMIT",
        "OMP_DYNAMIC",
        "MKL_DYNAMIC",
    }
    assert environment["OMP_NUM_THREADS"] == "2"
    assert "test-only-must-not-cross-boundary" not in environment.values()


def test_actual_child_environment_and_accounting(tmp_path, monkeypatch):
    if os.name != "nt":
        with pytest.raises(BackendError, match="Windows Job Objects"):
            run_process((sys.executable,), tmp_path, limits())
        return
    monkeypatch.setenv("FEA_DATABASE_URL", "test-only-must-not-cross-boundary")
    argv, output = command(
        tmp_path,
        "import json, os\nfrom pathlib import Path\n"
        "Path('env.json').write_text(json.dumps(dict(os.environ)))\n"
        "print('bounded diagnostic')\n",
    )
    result = run_process(argv, output, limits())
    assert result.error_code is None and result.exit_code == 0
    assert result.peak_memory_bytes > 0 and result.elapsed_ms > 0
    assert result.log_bytes == len(b"bounded diagnostic\r\n")
    environment = json.loads((output / "env.json").read_text())
    assert "FEA_DATABASE_URL" not in environment
    assert environment["OPENBLAS_NUM_THREADS"] == "1"


@pytest.mark.parametrize(
    "failure", ["WALL_TIME_LIMIT", "CPU_TIME_LIMIT", "OUTPUT_LIMIT", "PROCESS_CRASH", "CANCELLED"]
)
def test_real_failure_and_tree_termination(tmp_path, failure):
    if os.name != "nt":
        return  # Windows acceptance only; unsupported path is tested above, not Linux acceptance.
    code = (
        "import subprocess, sys, time, os\nfrom pathlib import Path\n"
        "p=subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(60)'])\n"
        "Path('grandchild.pid').write_text(str(p.pid))\n"
    )
    if failure == "CPU_TIME_LIMIT":
        code += "while True: pass\n"
    elif failure == "OUTPUT_LIMIT":
        code += "while True: print('x'*8192, flush=True)\n"
    elif failure == "PROCESS_CRASH":
        code += "os._exit(37)\n"
    else:
        code += "time.sleep(60)\n"
    argv, output = command(tmp_path, code)
    result = run_process(
        argv,
        output,
        limits(
            wall_seconds=0.8 if failure == "WALL_TIME_LIMIT" else 10.0,
            cpu_seconds=0.4 if failure == "CPU_TIME_LIMIT" else 8.0,
        ),
        cancel=lambda: failure == "CANCELLED" and (output / "grandchild.pid").exists(),
    )
    assert result.error_code == failure
    wait_dead(result.pid)
    wait_dead(int((output / "grandchild.pid").read_text()))


def test_memory_limit_rejects_real_allocation(tmp_path):
    if os.name != "nt":
        return
    argv, output = command(
        tmp_path,
        "from pathlib import Path\na=[]\ntry:\n"
        " while len(a)<128: a.append(bytearray(1024*1024))\n"
        "except MemoryError:\n Path('blocked').write_text(str(len(a)))\n",
    )
    result = run_process(argv, output, limits(memory_mib=64))
    assert result.error_code is None
    assert 0 < int((output / "blocked").read_text()) < 64
    # Keep the actual OS high-water counter, including a failed allocation's
    # transient accounting. Allocation success/failure proves enforcement.
    assert result.peak_memory_bytes > 0


def test_parent_death_closes_job_and_kills_tree(tmp_path):
    if os.name != "nt":
        return
    supervisor = tmp_path / "supervisor.py"
    supervisor.write_text(
        "import sys, time\nfrom pathlib import Path\n"
        "from fea_backend.infrastructure.processes.windows import WindowsJob\n"
        "from fea_backend.workers.monitor.process import child_environment\n"
        "p=WindowsJob((sys.executable,'-I','-c',"
        '"import subprocess,sys,time; from pathlib import Path; '
        "g=subprocess.Popen([sys.executable,'-I','-c','import time; time.sleep(60)']); "
        "Path('grandchild.pid').write_text(str(g.pid)); time.sleep(60)\"),"
        "Path.cwd(),child_environment(Path.cwd(),1),128*1048576,30)\n"
        "Path('child.pid').write_text(str(p.pid))\ntime.sleep(60)\n",
        encoding="utf-8",
    )
    process = subprocess.Popen([sys.executable, "-I", str(supervisor)], cwd=tmp_path)
    try:
        until = time.monotonic() + 10
        while not (tmp_path / "grandchild.pid").exists() and time.monotonic() < until:
            assert process.poll() is None
            time.sleep(0.02)
        child = int((tmp_path / "child.pid").read_text())
        grandchild = int((tmp_path / "grandchild.pid").read_text())
        assert alive(child) and alive(grandchild)
        process.kill()  # no finally/atexit in supervisor; job handle closes in the OS
        process.wait(timeout=10)
        wait_dead(child)
        wait_dead(grandchild)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)


def test_callback_failure_still_kills_child(tmp_path):
    if os.name != "nt":
        return
    argv, output = command(tmp_path, "import time; time.sleep(60)")

    def fail():
        raise BackendError("LEASE_OWNERSHIP_LOST", "Injected lost ownership")

    with pytest.raises(BackendError) as caught:
        run_process(argv, output, limits(), tick=fail)
    assert caught.value.code == "LEASE_OWNERSHIP_LOST"
