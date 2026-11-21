"""Capture the UI increment before editing; preserve S1/S2 evidence."""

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
value = dict(started_at=datetime.now(UTC).isoformat(), scope="R11-S3 minimum 3D modal request/results UI and actual PG/browser acceptance",
    sources=inventory(backend / "src", "*.py"), frontend=inventory(root / "frontend/src"),
    tests=inventory(backend / "tests", "*.py"), frontend_tests=inventory(root / "frontend/tests"),
    contracts=inventory(backend / "contracts", "*.json"), migrations=inventory(backend / "migrations", "*.py"),
    predecessor=inventory(backend / "examples/native-completion"),
    locks={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in (backend / "uv.lock", root / "frontend/package-lock.json")},
    gui_plan_sha256=hashlib.sha256((root / "docs/GUI_PLAN.zh-CN.en.md").read_bytes()).hexdigest())
(out / "baseline.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
prior = out / "prior-documents"
prior.mkdir()
for path in (root / "plans/native-completion-2026-11-01/EXECUTION_STATUS.md", root / "plans/native-completion-2026-11-01/implementation-notes/R11.md", root / "plans/native-completion-2026-11-01/development-log.md", backend / "README.md", backend / "implementation-status.md", backend / "docs/modal-production.md"):
    (prior / path.name).write_bytes(path.read_bytes())
with (root / "plans/native-completion-2026-11-01/development-log.md").open("a", encoding="utf-8") as f:
    f.write("\n## 2026-11-06 — R11-S3 start\n\n"
        "Continue the authorized R11 after the qualified S2 Windows backend. Select minimum "
        "3D mass/modal inputs and result tables in the existing analysis workflow, with saved "
        "project/source/undo/import state, frozen plan review, shared queue/retry/history and "
        "typed result routing. Preserve dynamic definitions; never submit static results as "
        "modal or display shapes as physical displacement. Use real disposable PG/installed "
        "Worker/browser acceptance and affected static regressions. Preserve all S1/S2 receipts, "
        "numerical kernels/limits, vendor interfaces, locks and user GUI-plan edits. R12 full "
        "interaction/animation remains separate; no new queue, vendor execution, production "
        "deployment, commit/push or agents. Evidence step R11/run S3 prevents replay collisions.\n")
print(json.dumps(dict(sources=len(value["sources"]), predecessor_files=len(value["predecessor"]))))
