"""Capture the R21 start without changing historical evidence."""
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
value = {"started_at": datetime.now(UTC).isoformat(), "platform": "Windows",
         "scope": "R21 static CSV and versioned JSON engineering exchange; shared durable queue",
         "source": hashes(backend / "src", "*.py"),
         "frontend": hashes(root / "frontend/src"),
         "contracts": hashes(backend / "contracts", "*.json"),
         "predecessor_evidence": hashes(backend / "examples/native-completion/R10"),
         "locks": {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in (backend / "uv.lock", root / "frontend/package-lock.json")},
         "git_status": subprocess.check_output(["git", "status", "--short"], cwd=root, text=True)}
path = out / "baseline.json"
if path.exists():
    raise SystemExit("Baseline already exists; refusing to overwrite")
path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
with (root / "plans/native-completion-2026-11-01/development-log.md").open("a", encoding="utf-8") as stream:
    stream.write("\n## R21 start — 2026-11-05\n\n"
                 "Continuing after R10. R08 indexed queries and R09/R10 frozen result workflows exist; "
                 "the export API still returns 501. Baseline captures current dirty sources, actual contracts, "
                 "locks and all R10 evidence. Preserve prior edits and five retained vendor interfaces. "
                 "Selected scope: bounded static-result CSV plus `fea-static-exchange/1` JSON with query rows, "
                 "units, availability, provenance, quality and explicit uncovered checks. Reuse the PostgreSQL "
                 "analysis_jobs queue, reservations, leases/fences and staged artifact storage. No new solver, "
                 "numerical changes, vendor execution or report design-pass conclusions. No HTML/PDF selected. "
                 "Implement and verify backend first, then current result-page controls and authenticated download.\n")
print(json.dumps({"baseline": str(path), "sources": len(value["source"]), "contracts": len(value["contracts"])}))
