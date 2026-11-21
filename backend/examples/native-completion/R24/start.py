"""Capture R24 local lifecycle inputs before implementation; preserve R23 evidence."""
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent
def hashes(folder, pattern="*"):
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob(pattern)) if p.is_file() and "__pycache__" not in p.parts}
path=out/"baseline.json"
assert not path.exists()
value=dict(started_at=datetime.now(UTC).isoformat(),scope="R24 Windows local static lifecycle/recovery",
    backend=hashes(backend/"src","*.py"),frontend=hashes(root/"frontend/src"),
    contracts=hashes(backend/"contracts","*.json"),migrations=hashes(backend/"migrations","*.py"),
    drivers=hashes(backend/"tests","*.py"),scripts=hashes(backend/"scripts"),
    predecessor=hashes(backend/"examples/native-completion/R23"),
    locks={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
           for p in (backend/"uv.lock",root/"frontend/package-lock.json")},
    git_status=subprocess.check_output(["git","status","--short"],cwd=root,text=True))
path.write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
with (root/"plans/native-completion-2026-11-01/development-log.md").open("a",encoding="utf-8") as stream:
    stream.write("\n## 2026-11-06 — R24 local start\n\n"
        "R23 Windows selected profile is ready; R02/R22/R23 overall remain PARTIAL. "
        "Selected R24 scope is existing Windows/local native static revisions/plans/results, indexed "
        "blocks, meshes and durable CSV/JSON exports: conservative scoped GC, coordinated backup, "
        "isolated restore/migration rehearsal and existing UI failure/recovery behavior. Reuse "
        "operator maintenance, private store, queue/fencing and installed environment. Preserve "
        "all R23 evidence, locks, vendor interfaces and dirty user edits. No modal/history/study/agent "
        "domains are invented; unsupported/future references must be retained/fail closed. No "
        "production data, real Supabase cutover, cloud/Linux acceptance, RPO/RTO target, commit/push/deploy "
        "or later-step work. Inspection finds GC only checks result_sets references and restore validates "
        "result/plan payloads but not durable export outputs; investigate current reference graph first.\n")
print(json.dumps(dict(sources=len(value["backend"]),R23_evidence_files=len(value["predecessor"]))))
