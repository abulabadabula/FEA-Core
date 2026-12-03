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
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

WORKSPACE = Path("/vercel/sandbox")
ROOT = WORKSPACE / "job"
CONTEXT_FILE = ".fea-context.json"
RUNTIME_FILE = ".fea-runtime.whl"
RUNNER_FILE = ".fea-runner.py"
PYTHON = "/vercel/sandbox/backend/.venv/bin/python"
OUTPUT_ARCHIVE = "output.pack"
FILES = frozenset(
    {"outcome.json", "header.json", "raw.json", "fields.bin", "fields.jsonl", "progress.jsonl"}
)
PDELTA_FILES = frozenset({"outcome.json", "advanced.json", "progress.jsonl", "pdelta-failure.json"})


def unpack_runtime(wheel: Path, fingerprint: str, destination: Path) -> None:
    """Extract a bounded reviewed package, never pip-install or run verification code."""
    if len(fingerprint) != 64 or any(c not in "0123456789abcdef" for c in fingerprint):
        raise ValueError("PINNED_RUNTIME_UNAVAILABLE")
    with wheel.open("rb") as stream:
        data = stream.read(2_097_153)
    if len(data) > 2_097_152 or hashlib.sha256(data).hexdigest() != fingerprint:
        raise ValueError("PINNED_RUNTIME_UNAVAILABLE")
    from io import BytesIO

    with zipfile.ZipFile(BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > 1200 or sum(item.file_size for item in members) > 16_777_216:
            raise ValueError("PINNED_RUNTIME_UNAVAILABLE")
        names = set()
        for item in members:
            relative = PurePosixPath(item.filename)
            if (
                relative.is_absolute()
                or ".." in relative.parts
                or "\\" in item.filename
                or ":" in item.filename
                or item.filename in names
                or item.flag_bits & 1
                or stat.S_ISLNK(item.external_attr >> 16)
            ):
                raise ValueError("PINNED_RUNTIME_UNAVAILABLE")
            names.add(item.filename)
        if (
            not {"fea_backend/__init__.py", "fea_backend/solvers/native/cloud_receipt.json"}
            <= names
        ):
            raise ValueError("PINNED_RUNTIME_UNAVAILABLE")
        destination.mkdir(mode=0o700)
        for item in members:
            if not item.filename.startswith("fea_backend/") or item.is_dir():
                continue
            target = destination.joinpath(*PurePosixPath(item.filename).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(archive.read(item))


def entries(directory: Path, maximum: int, allowed: frozenset[str] = FILES) -> tuple[int, list[dict[str, Any]]]:
    total = 0
    records: list[dict[str, Any]] = []
    for path in directory.iterdir():
        info = path.lstat()
        if (
            path.name not in allowed
            or not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or len(records) >= len(allowed)
        ):
            raise ValueError("OUTPUT_INVALID")
        total += info.st_size
        if total > maximum:
            raise ValueError("OUTPUT_LIMIT")
        records.append({"name": path.name, "size": info.st_size})
    return total, records


def pack_output(
    output: Path, records: list[dict[str, Any]], archive: Path
) -> str:
    # The manifest describes consecutive, uncompressed byte ranges in this order.
    digest = hashlib.sha256()
    with archive.open("xb") as stream:
        for record in records:
            with (output / record["name"]).open("rb") as member:
                data = member.read(record["size"] + 1)
            if len(data) != record["size"]:
                raise ValueError("OUTPUT_INVALID")
            record["sha256"] = hashlib.sha256(data).hexdigest()
            stream.write(data)
            digest.update(data)
    return digest.hexdigest()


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


def supervise(
    command: list[str], limits: dict[str, Any], root: Path, allowed: frozenset[str] = FILES
) -> dict[str, Any]:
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
                    count, _ = entries(output, limits["output_bytes"], allowed)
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
        count, records = entries(output, limits["output_bytes"], allowed)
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
    archive_sha256 = None
    if code is None:
        # Package only after killing the entire process group.
        records.sort(key=lambda item: item["name"])
        archive_sha256 = pack_output(output, records, root / OUTPUT_ARCHIVE)
    else:
        count, records = 0, []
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
        "archive_sha256": archive_sha256,
    }


def main() -> None:
    if len(sys.argv) != 2 and (len(sys.argv) != 3 or sys.argv[2] != "p_delta"):
        raise ValueError("PINNED_RUNTIME_UNAVAILABLE")
    ROOT.mkdir(mode=0o700)
    runtime = ROOT / "runtime"
    started = time.monotonic()
    unpack_runtime(WORKSPACE / RUNTIME_FILE, sys.argv[1], runtime)
    unpack_ms = (time.monotonic() - started) * 1000
    with (WORKSPACE / CONTEXT_FILE).open("rb") as stream:
        data = stream.read(1048577)
    if len(data) > 1048576:
        raise ValueError("SOLVE_CONTEXT_INVALID")
    context = json.loads(data)
    limits = context["limits"]
    pdelta = len(sys.argv) == 3
    if pdelta and (context["task"]["kind"] != "p_delta" or not context["task"]["production_source"]):
        raise ValueError("SOLVE_CONTEXT_INVALID")
    module = "fea_backend.workers.advanced_child" if pdelta else "fea_backend.workers.child"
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
        [
            PYTHON,
            "-I",
            "-c",
            "import runpy,sys;sys.path.insert(0,sys.argv[1]);"
            "sys.argv=['fea-child',sys.argv[2]];"
            f"runpy.run_module({module!r},run_name='__main__')",
            str(runtime),
            str(WORKSPACE / CONTEXT_FILE),
        ],
        limits,
        ROOT,
        PDELTA_FILES if pdelta else FILES,
    )
    outcome = ROOT / "output/outcome.json"
    timings = (
        json.loads(outcome.read_text()).get("timings_ms", {})
        if receipt["measurements"]["error_code"] is None and outcome.is_file()
        else {}
    )
    timings["runtime_unpack"] = unpack_ms
    timings["process_total"] = receipt["measurements"]["elapsed_ms"]
    timings["process_bootstrap"] = max(0, timings["process_total"] - timings.get("child_total", 0))
    receipt["measurements"]["timings_ms"] = timings
    (ROOT / "receipt.json").write_text(json.dumps(receipt, allow_nan=False))


if __name__ == "__main__":
    main()
