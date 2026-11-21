"""Copy immutable runner receipts, never a database, into this stage's evidence."""

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

backend = Path(__file__).resolve().parents[4]
out = Path(__file__).parent
label = sys.argv[1]
assert re.fullmatch(r"[a-z0-9-]+", label)
index = {}
for log in sorted(out.glob("pg-*.log")):
    matches = re.findall(r"run-[0-9a-f]{32}", log.read_text(encoding="utf-8", errors="replace"))
    if not matches:
        continue
    run = backend / ".pg-test" / matches[-1]
    assert run.resolve().parent == (backend / ".pg-test").resolve()
    destination = out / log.stem
    destination.mkdir(exist_ok=True)
    checksums = {}
    for name in ("result.json", "native-profile.json", "pytest.xml", "pytest.log", "startup.log", "server.log"):
        source, target = run / name, destination / name
        if not source.exists():
            continue
        if not target.exists():
            shutil.copyfile(source, target)
        assert target.read_bytes() == source.read_bytes()
        checksums[name] = hashlib.sha256(target.read_bytes()).hexdigest()
    result = json.loads((run / "result.json").read_bytes())
    index[log.stem] = dict(run=run.name, result=result, checksums=checksums)
target = out / f"pg-index-{label}.json"
assert not target.exists()
target.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(archived_profiles=len(index), index=target.name)))
