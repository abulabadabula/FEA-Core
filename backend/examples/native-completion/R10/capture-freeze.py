"""Snapshot final application/contracts/build inputs; later verification must match."""

import hashlib
import json
from pathlib import Path

backend=Path(__file__).resolve().parents[3]
root=backend.parent
out=backend/"examples/native-completion/R10"


def hashes(folder,relative,pattern="*"):
    return {p.relative_to(relative).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob(pattern)) if p.is_file()}


value=dict(backend_source_sha256=hashes(backend/"src",backend,"*.py"),
           frontend_source_sha256=hashes(root/"frontend/src",root/"frontend"),
           contracts_sha256=hashes(backend/"contracts",backend,"*.json"),
           frontend_build_sha256=hashes(root/"frontend/dist",root/"frontend"),
           lock_sha256={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in (backend/"uv.lock",root/"frontend/package-lock.json")})
path=out/"frozen-source.json"
if path.exists():
    assert json.loads(path.read_text(encoding="utf-8"))==value,"Frozen input changed"
else:
    path.write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
native=json.loads((out/"regression-final-native.json").read_text(encoding="utf-8"))
assert native["source_sha256"]==value["backend_source_sha256"]==native["source_sha256_at_end"]
assert native["frozen_source"] and native["vendor_modules_imported"]==[] and native["exit_code"]==0
print(json.dumps(dict(status="matched",backend_sources=len(value["backend_source_sha256"]),frontend_sources=len(value["frontend_source_sha256"]),contracts=len(value["contracts_sha256"]))))
