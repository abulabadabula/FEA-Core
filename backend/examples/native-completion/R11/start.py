"""Capture R11's starting bytes once, before implementation."""

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent


def hashes(folder, pattern="*"):
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob(pattern))
        if p.is_file() and "__pycache__" not in p.parts
    }


target = out / "baseline.json"
assert not target.exists(), "Never replace the original baseline"
previous = {}
for directory in sorted(out.parent.iterdir()):
    if directory.is_dir() and directory.name != "R11":
        previous.update(hashes(directory))
value = dict(
    started_at=datetime.now(UTC).isoformat(),
    scope="R11-S1 frozen modal inputs and independent quality gate; production remains disabled",
    backend=hashes(backend / "src", "*.py"),
    frontend=hashes(root / "frontend/src"),
    contracts=hashes(backend / "contracts", "*.json"),
    migrations=hashes(backend / "migrations", "*.py"),
    tests=hashes(backend / "tests", "*.py"),
    predecessor=previous,
    locks={
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (backend / "uv.lock", root / "frontend/package-lock.json")
    },
    user_gui_plan=hashlib.sha256((root / "docs/GUI_PLAN.zh-CN.en.md").read_bytes()).hexdigest(),
    git_status=subprocess.check_output(["git", "status", "--short"], cwd=root, text=True),
)
target.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
with (root / "plans/native-completion-2026-11-01/development-log.md").open("a", encoding="utf-8") as f:
    f.write(
        "\n## 2026-11-06 — R11-S1 start\n\n"
        "Continue the independent Windows R11 branch after R30-S1. Read R11/common/plan/status "
        "and the existing local advanced3d modal/mass implementation. Select a genuine first "
        "subphase: frozen compiled modal input binding and a separate fail-closed modal quality "
        "gate, independently rebuilding K/M/T and checking raw modal output. Preserve local "
        "kernel physics, static plans/results, locks, all predecessor evidence and vendor "
        "interfaces. No production engine registration or readiness claim until the existing "
        "PG/Worker/publication/query/UI path is wired and verified in a subsequent subphase. "
        "Keep R11 PARTIAL; local numerical acceptance is not production Worker acceptance. "
        "Use analytical/matrix references and adversarial result mutations under the native-only "
        "governor; no vendor imports, separate queue, deployment, commit or sub-agent.\n"
    )
print(json.dumps(dict(sources=len(value["backend"]), predecessor_files=len(previous))))
