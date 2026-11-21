"""Retain the R30-S1 starting state before release-profile implementation."""
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent

def hashes(folder, pattern="*"):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob(pattern)) if p.is_file() and "__pycache__" not in p.parts}

path = out / "baseline.json"
assert not path.exists()
value = dict(started_at=datetime.now(UTC).isoformat(), scope="R30-S1 Windows/local static milestone",
    backend=hashes(backend / "src", "*.py"), frontend=hashes(root / "frontend/src"),
    contracts=hashes(backend / "contracts", "*.json"), migrations=hashes(backend / "migrations", "*.py"),
    drivers=hashes(backend / "tests", "*.py"), scripts=hashes(backend / "scripts"),
    predecessor=hashes(backend / "examples/native-completion/R24"),
    locks={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
           for p in (backend / "uv.lock", root / "frontend/package-lock.json")},
    user_gui_plan=hashlib.sha256((root / "docs/GUI_PLAN.zh-CN.en.md").read_bytes()).hexdigest(),
    git_status=subprocess.check_output(["git", "status", "--short"], cwd=root, text=True))
path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
with (root / "plans/native-completion-2026-11-01/development-log.md").open("a", encoding="utf-8") as stream:
    stream.write("\n## 2026-11-06 — R30-S1 start\n\n"
        "Continue the authorized default queue after R24 local. Select Windows/local small native "
        "linear-static milestone: current 2D/3D beams, Cartesian plane/shell and selected connected "
        "building/mesh workflows, indexed results, exports and isolated recovery. Build an explicit "
        "scope and fail-closed evidence checker; execute a fresh complete ordinary native profile, "
        "key PG/fault/installed checks and actual representative browser workflows on frozen sources. "
        "Preserve R24 evidence, user GUI edits, numerical kernels, locks and vendor interfaces. "
        "Reuse the verified R24 wheel/environment when bytes match. Separate selected local gate "
        "readiness from original full G1, Linux/clean VM/cloud/large-model/real-data migration and "
        "future S2-S4 domains. No deployment, cutover, commit/push, new chat or sub-agent.\n")
print(json.dumps(dict(sources=len(value["backend"]), predecessor_files=len(value["predecessor"]))))
