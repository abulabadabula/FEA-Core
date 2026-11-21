"""Pin the final code, public contracts, delivery wheel, documents and S3 receipts."""

import hashlib
import json
from pathlib import Path

out = Path(__file__).resolve().parent
backend = out.parents[3]
root = backend.parent
assert backend.name == "backend" and out.name == "S1"
receipt = json.loads((out / "acceptance.json").read_text(encoding="utf-8"))
assert receipt["subphase_status"] == "READY_FOR_REVIEW"
target = out / "artifact-map.json"
assert not target.exists()
files = set()
for folder, pattern in (
    (out, "*"), (backend / "src", "*.py"), (backend / "contracts", "*.json"),
    (backend / "migrations", "*.py"), (root / "frontend/src", "*"),
    (root / "frontend/dist", "*"),
):
    files.update(p for p in folder.rglob(pattern)
                 if p.is_file() and "__pycache__" not in p.parts and p != target)
files.update(root / name for name in (
    ".tools/native-completion-r11-s3/fea_backend-0.1.0-py3-none-any.whl",
    "backend/uv.lock", "frontend/package-lock.json", "frontend/README.md",
    "backend/README.md", "backend/implementation-status.md", "backend/Agent.md",
    "backend/Architecture.md", "backend/docs/modal-production.md", "backend/development-log.md",
    "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
    "plans/native-completion-2026-11-01/development-log.md",
    "plans/native-completion-2026-11-01/implementation-notes/R11.md",
    "plans/native-completion-2026-11-01/implementation-notes/R12.md",
    "backend/docs/native-advanced-3d.md",
))
hashes = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
          for p in sorted(files)}
target.write_text(json.dumps(dict(status="passed", files=hashes), indent=2) + "\n", encoding="utf-8")
assert all(hashlib.sha256((root / name).read_bytes()).hexdigest() == sha for name, sha in hashes.items())
print(json.dumps(dict(status="passed", files=len(hashes))))
