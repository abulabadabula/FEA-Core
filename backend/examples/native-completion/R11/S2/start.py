"""Retain S1 and all previous receipts before the R11 production increment."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

backend = Path(__file__).resolve().parents[4]
root = backend.parent
out = Path(__file__).parent


def inventory(folder, pattern="*"):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob(pattern)) if p.is_file() and "__pycache__" not in p.parts
            and not p.is_relative_to(out)}


assert not (out / "baseline.json").exists()
value = dict(started_at=datetime.now(UTC).isoformat(),
    scope="R11-S2 production plan, verified adapter, isolated child, typed publication/query",
    sources=inventory(backend / "src", "*.py"),
    tests=inventory(backend / "tests", "*.py"),
    contracts=inventory(backend / "contracts", "*.json"),
    frontend=inventory(root / "frontend/src"),
    migrations=inventory(backend / "migrations", "*.py"),
    predecessor=inventory(backend / "examples/native-completion"),
    locks={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
           for p in (backend / "uv.lock", root / "frontend/package-lock.json")},
    gui_plan_sha256=hashlib.sha256((root / "docs/GUI_PLAN.zh-CN.en.md").read_bytes()).hexdigest())
(out / "baseline.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
prior = out / "prior-documents"
prior.mkdir()
for name in ("development-log.md", "EXECUTION_STATUS.md", "implementation-notes/R11.md"):
    source = root / "plans/native-completion-2026-11-01" / name
    (prior / source.name).write_bytes(source.read_bytes())
with (root / "plans/native-completion-2026-11-01/development-log.md").open("a", encoding="utf-8") as f:
    f.write("\n## 2026-11-06 — R11-S2 start\n\n"
        "Continue authorized R11 after S1. Reuse its independent quality gate in the existing "
        "frozen plan, startup-verified adapter, isolated child and fenced atomic publisher. "
        "Use explicitly typed modal results/queries, preserving static result semantics. "
        "Aim at actual disposable PostgreSQL success/fault/query proof and installed current "
        "wheel; no local-only proof substituted for Worker acceptance. Minimum UI/complete "
        "R11 readiness remains outstanding until actually implemented and tested. Preserve all "
        "S1/prior receipts and existing numerical kernels, limits, locks, user GUI edits and "
        "vendor interfaces. No separate queue, vendor execution, real database, commit, push, "
        "deployment or agents. Current documentation is snapshotted before updating; old "
        "artifact maps describe historical document bytes.\n")
print(json.dumps(dict(sources=len(value["sources"]), preserved=len(value["predecessor"])) ))
