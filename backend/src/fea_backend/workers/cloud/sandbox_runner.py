"""Trusted stdlib-only Linux supervisor, uploaded by the parent, never user supplied.

The VM has no credentials, routes, or outbound network. This supervisor additionally
enforces the frozen process limits and emits a bounded file receipt. The parent
still validates the existing numerical provenance and owns publication.
"""

import hashlib
import json
import math
import os
import signal
import stat
import subprocess
import time
from pathlib import Path
from typing import Any

ROOT = Path("/vercel/sandbox/job")
PYTHON = "/vercel/sandbox/backend/.venv/bin/python"
FILES = frozenset(
    {"outcome.json", "header.json", "raw.json", "fields.bin", "fields.jsonl", "progress.jsonl"}
)


def entries(directory: Path, maximum: int) -> tuple[int, list[dict[str, Any]]]:
    total = 0
    records: list[dict[str, Any]] = []
    for path in directory.iterdir():
        info = path.lstat()
        if (
            path.name not in FILES
            or not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or len(records) >= len(FILES)
        ):
            raise ValueError("OUTPUT_INVALID")
        total += info.st_size
        if total > maximum:
            raise ValueError("OUTPUT_LIMIT")
        records.append({"name": path.name, "size": info.st_size})
    return total, records


def process_group(group: int) -> tuple[int, int]:
    """Aggregate current CPU and RSS for the isolated process group via procfs."""
    ticks = os.sysconf("SC_CLK_TCK")
    pages = os.sysconf("SC_PAGE_SIZE")
    cpu = rss = 0
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            # comm may contain spaces and parentheses; fields after the final ')' are fixed.
            fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            if int(fields[2]) == group:
                cpu += (int(fields[11]) + int(fields[12])) * 1000 // ticks
                rss += max(0, int(fields[21])) * pages
        except (FileNotFoundError, ProcessLookupError):
            pass
    return cpu, rss


def supervise(command: list[str], limits: dict[str, Any], root: Path) -> dict[str, Any]:
    import resource  # Only loaded inside Linux; importing this file on Windows is harmless.

    output = root / "output"
    output.mkdir(mode=0o700)
    logs = (root / "stdout.log", root / "stderr.log")
    started = time.monotonic()
    code = None
    cpu = peak = 0

    def restrict() -> None:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
        memory = limits["memory_mib"] * 1048576
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        seconds = max(1, math.ceil(limits["cpu_seconds"]))
        resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))
        size = limits["output_bytes"]
        resource.setrlimit(resource.RLIMIT_FSIZE, (size, size))

    environment = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(root),
        "TMPDIR": str(root),
        "LANG": "C.UTF-8",
        "FEA_OFFLINE_VERIFICATION": "1",
        "OMP_NUM_THREADS": "1",
        "OMP_THREAD_LIMIT": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
        "VECLIB_MAXIMUM_THREADS": "1",
    }
    with logs[0].open("xb") as stdout, logs[1].open("xb") as stderr:
        process = subprocess.Popen(
            command,
            cwd=output,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            start_new_session=True,
            preexec_fn=restrict,
        )
        try:
            while True:
                current_cpu, rss = process_group(process.pid)
                cpu, peak = max(cpu, current_cpu), max(peak, rss)
                try:
                    count, _ = entries(output, limits["output_bytes"])
                except ValueError as exc:
                    code = str(exc)
                log_bytes = sum(p.stat().st_size for p in logs)
                if log_bytes > limits["log_bytes"]:
                    code = "OUTPUT_LIMIT"
                elif rss > limits["memory_mib"] * 1048576:
                    code = "OUT_OF_MEMORY"
                elif cpu >= limits["cpu_seconds"] * 1000:
                    code = "CPU_TIME_LIMIT"
                elif time.monotonic() - started >= limits["wall_seconds"]:
                    code = "WALL_TIME_LIMIT"
                elif (root / "cancel.signal").exists():
                    code = "CANCELLED"
                if code is not None or process.poll() is not None:
                    break
                time.sleep(0.02)
        finally:
            # A root exit never implies descendants stopped writing files.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=5)
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = max(cpu, int((usage.ru_utime + usage.ru_stime) * 1000))
    peak = max(peak, int(usage.ru_maxrss) * 1024)
    log_bytes = sum(p.stat().st_size for p in logs)
    try:
        count, records = entries(output, limits["output_bytes"])
    except ValueError as exc:
        count, records = 0, []
        code = code or str(exc)
    if log_bytes > limits["log_bytes"]:
        code = code or "OUTPUT_LIMIT"
    if code is None and process.returncode != 0:
        code = (
            "CPU_TIME_LIMIT"
            if process.returncode in {-signal.SIGXCPU, -signal.SIGKILL}
            and cpu >= limits["cpu_seconds"] * 1000
            else "OUTPUT_LIMIT"
            if process.returncode == -signal.SIGXFSZ
            else "PROCESS_CRASH"
        )
    # Hash after the entire group has been killed; no writer races during download.
    for record in records:
        data = (output / record["name"]).read_bytes()
        record["sha256"] = hashlib.sha256(data).hexdigest()
    return {
        "measurements": {
            "isolation": "vercel-sandbox-linux/1",
            "pid": process.pid,
            "exit_code": process.returncode,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "cpu_ms": cpu,
            "peak_memory_bytes": peak,
            "log_bytes": log_bytes,
            "output_bytes": count,
            "error_code": code,
        },
        "files": records,
    }


def main() -> None:
    with (ROOT / "context.json").open("rb") as stream:
        data = stream.read(1048577)
    if len(data) > 1048576:
        raise ValueError("SOLVE_CONTEXT_INVALID")
    limits = json.loads(data)["limits"]
    # Defense in depth; the parent validates the typed frozen context as well.
    if not (
        0 < limits["wall_seconds"] <= 30
        and 0 < limits["cpu_seconds"] <= 30
        and 32 <= limits["memory_mib"] <= 512
        and 1024 <= limits["output_bytes"] <= 1048576
        and 0 <= limits["log_bytes"] <= 65536
        and limits["blas_threads"] == 1
    ):
        raise ValueError("SOLVE_CONTEXT_INVALID")
    receipt = supervise(
        [PYTHON, "-I", "-m", "fea_backend.workers.child", str(ROOT / "context.json")],
        limits,
        ROOT,
    )
    (ROOT / "receipt.json").write_text(json.dumps(receipt, allow_nan=False))


if __name__ == "__main__":
    main()
