"""Execute the actual local frontend checks/build and retain their bounded receipt."""
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent
log = out / "frontend.log"
command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", "npm run check:native"]
started = time.monotonic()
with log.open("wb") as stream:
    result = subprocess.run(command, cwd=root / "frontend", stdout=stream, stderr=subprocess.STDOUT,
        env={**os.environ, "FEA_NATIVE_EVIDENCE_STEP":"R30", "VITE_FEA_PROFILE":"local", "VITE_FEA_API_URL":""},
        timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
output = log.read_text(encoding="utf-8", errors="replace")
def count(label):
    matches = re.findall(r"(?m)^.*?" + label + r" (\d+)\s*$", output)
    assert len(matches) == 1, (label, matches)
    return int(matches[0])
value = dict(exit_code=result.returncode, command=command, elapsed_seconds=time.monotonic()-started,
             tests=count("tests"), passed=count("pass"), failed=count("fail"),
             build_passed="built in" in output,
             log=log.relative_to(root).as_posix(), log_sha256=hashlib.sha256(log.read_bytes()).hexdigest())
(out / "frontend-runner.json").write_text(json.dumps(value, indent=2)+"\n",encoding="utf-8")
print(json.dumps(value))
raise SystemExit(result.returncode)
