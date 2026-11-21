"""Actual Worker CLI with file-backed logs and the unchanged 45-second bound."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from tests.evidence import completion_evidence


def run_worker(environment):
    directory = completion_evidence("R21") / "worker-cli"
    directory.mkdir(parents=True, exist_ok=True)
    name = uuid4().hex
    stdout, stderr = directory / (name + ".stdout"), directory / (name + ".stderr")
    python = str(Path(os.environ.get("FEA_R21_WORKER_PYTHON", sys.executable)).resolve())
    command = [python, "-I", "-m", "fea_backend.workers", "--once"]
    started, timed_out = time.monotonic(), False
    with stdout.open("w", encoding="utf-8") as output, stderr.open("w", encoding="utf-8") as error:
        process = subprocess.Popen(
            command,
            env=environment,
            stdout=output,
            stderr=error,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            code = process.wait(timeout=45)
        except subprocess.TimeoutExpired:
            timed_out = True
            process.kill()
            process.wait(timeout=5)
            code = 124
    (directory / (name + ".json")).write_text(
        json.dumps(
            dict(
                command=command,
                engine_allowlist=json.loads(environment["FEA_SOLVER_ALLOWLIST"]),
                wall_limit_seconds=45,
                elapsed_seconds=time.monotonic() - started,
                timed_out=timed_out,
                exit_code=code,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    assert not timed_out, "Worker CLI exceeded 45 seconds: " + name
    assert code == 0, stdout.read_text(encoding="utf-8") + stderr.read_text(encoding="utf-8")
    outcome = json.loads(stdout.read_text(encoding="utf-8"))
    assert outcome["status"] == "processed", outcome
    return outcome
