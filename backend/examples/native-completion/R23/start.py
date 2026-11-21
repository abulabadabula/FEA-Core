"""Record R23 Windows starting inputs and immutable R22 predecessor evidence."""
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
assert not path.exists()
value = dict(started_at=datetime.now(UTC).isoformat(), scope="R23 Windows native reliability",
             backend=hashes(backend / "src", "*.py"), drivers=hashes(backend / "tests", "*.py"),
             scripts=hashes(backend / "scripts"), frontend=hashes(root / "frontend/src"),
             contracts=hashes(backend / "contracts", "*.json"),
             migrations=hashes(backend / "migrations", "*.py"),
             predecessor=hashes(backend / "examples/native-completion/R22"),
             locks={p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in (backend / "uv.lock", root / "frontend/package-lock.json")},
             git_status=subprocess.check_output(["git", "status", "--short"], cwd=root, text=True))
path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
with (root / "plans/native-completion-2026-11-01/development-log.md").open("a", encoding="utf-8") as f:
    f.write("\n## 2026-11-06 — R23 Windows start\n\n"
            "R22 Windows installed/runtime subset is ready; R22/Linux and R02 remain PARTIAL. "
            "Selected scope is the current native Windows profile, real PG isolation/failure matrix, "
            "controlled concurrent native processes and original access-violation/CPU-limit investigation, "
            "existing browser recovery/permissions and installed-byte verification. Read R23/common/plan/status, "
            "M18/M23-planar and native-advanced historical receipts. Previous PG failures have no complete "
            "JUnit; serial passes do not resolve concurrency. Preserve every R22 receipt, vendor interface, "
            "lock and dirty user edit. No new physics, vendor execution, Linux/cloud acceptance, production "
            "database, CI trigger, commit/push/deploy or later-step implementation. Budgets/assertions stay fixed. "
            "Record each failed or incomplete run independently; never merge rounds into one green suite.\n")
print(json.dumps(dict(sources=len(value["backend"]), predecessor_files=len(value["predecessor"]))))
