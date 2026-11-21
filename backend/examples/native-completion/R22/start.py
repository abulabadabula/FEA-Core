"""Capture R22 Windows inputs and immutable predecessor evidence before implementation."""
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
            for p in sorted(folder.rglob(pattern)) if p.is_file()}


path = out / "baseline.json"
assert not path.exists(), "Refusing to replace the start baseline"
value = dict(started_at=datetime.now(UTC).isoformat(), scope="R22 Windows installation/runtime",
    source=hashes(backend / "src", "*.py"), contracts=hashes(backend / "contracts", "*.json"),
    frontend=hashes(root / "frontend/src"), migrations=hashes(backend / "migrations", "*.py"),
    predecessor=hashes(backend / "examples/native-completion/R21"),
    locks={p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
           for p in (backend / "uv.lock", root / "frontend/package-lock.json")},
    git_status=subprocess.check_output(["git", "status", "--short"], cwd=root, text=True))
path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
with (root / "plans/native-completion-2026-11-01/development-log.md").open("a", encoding="utf-8") as f:
    f.write("\n## 2026-11-06 — R22 Windows start\n\n"
            "R21 is ready for review. Its 281-source noneditable native package, schema0012, "
            "actual PG/CLI/SDK/browser workflows and private export artifacts provide the required "
            "small Windows subset; R02 remains PARTIAL. Preserve all prior dirty edits, R21 receipts "
            "and the five vendor interfaces. Selected scope: reproducible native-only Windows "
            "init/doctor/serve/worker/scheduler, real resource/tree/failure/restart/fencing evidence "
            "and current connection/runtime documentation. The existing process architecture is reused. "
            "No user database, production deployment, vendor execution, new queue or Linux acceptance. "
            "R22 overall must remain PARTIAL until real Linux execution is implemented and tested. "
            "Existing runtime/workers runbooks incorrectly mention vendor engines and old schema heads; "
            "current runtime code is examined before making minimal fixes. Baseline records source, "
            "contracts, frontend, migrations, locks and all R21 evidence.\n")
print(json.dumps(dict(sources=len(value["source"]), predecessor_files=len(value["predecessor"]))))
