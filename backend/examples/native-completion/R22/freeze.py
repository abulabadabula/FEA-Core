"""Freeze review inputs before the final affected regression; refuse replacement."""
import hashlib
import json
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent

def hashes(folder, pattern="*"):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob(pattern)) if p.is_file()}

path = out / "frozen-inputs.json"
assert not path.exists()
value = dict(backend=hashes(backend / "src", "*.py"),
             frontend=hashes(root / "frontend/src"),
             contracts=hashes(backend / "contracts", "*.json"),
             drivers=hashes(backend / "tests", "*.py"), scripts=hashes(backend / "scripts"),
             migrations=hashes(backend / "migrations", "*.py"),
             build=hashes(root / "frontend/dist"))
path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
print(json.dumps({key: len(items) for key, items in value.items()}))
