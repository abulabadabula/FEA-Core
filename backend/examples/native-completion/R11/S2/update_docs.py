"""Update current capability summaries; preserve the dated S1 record below."""

from pathlib import Path

backend = Path(__file__).resolve().parents[4]
root = backend.parent
plans = root / "plans/native-completion-2026-11-01"
summary = (
    "R11 PARTIAL (2026-11-06): selected R11-S2 Windows/local modal backend READY_FOR_REVIEW. "
    "The opt-in native engine reuses frozen PG plans, queue/lease/fence, isolated child, independent "
    "quality and atomic publication; typed bounded modal queries, Python/web clients and backup "
    "recovery are implemented. Final source passes2298 complete native,130 frontend/build and41 "
    "distinct real-PG tests across four independently green profiles, including actual installed "
    "Worker/TCP SDK, generated spatial mesh and restore. 293 application sources,13 migrations "
    "and34 installed distributions match the noneditable wheel;241 public JSONs/288 web types "
    "are synchronized. All2334 predecessor files, vendor interfaces, locks and user GUI-plan "
    "bytes are preserved. Minimum modal request/result UI and real browser acceptance remain "
    "outstanding; next R11-S3. Actual Linux/sparse scale/cloud/full G1 remain unqualified. "
    "See [S2 scope/evidence](../plans/native-completion-2026-11-01/implementation-notes/R11-S2.md), "
    "[production contract](docs/modal-production.md) and [receipt](examples/native-completion/R11/S2/acceptance.json)."
)
for name in ("README.md", "implementation-status.md"):
    path = backend / name
    old = path.read_text(encoding="utf-8")
    assert old.startswith("R11 PARTIAL (2026-11-06):") and "R11-S2 Windows/local" not in old[:300]
    path.write_text(summary + "\n\nHistorical R11-S1 snapshot (superseded above):\n\n" + old, encoding="utf-8")
path = plans / "EXECUTION_STATUS.md"
content = path.read_text(encoding="utf-8")
lines = content.splitlines()
for i, line in enumerate(lines):
    if line.startswith("Current work:"):
        lines[i] = (
            "Current work: R11 PARTIAL; R11-S2 Windows/local backend READY_FOR_REVIEW. Opt-in "
            "modal PG plans/verified adapter/isolated child/independent quality/atomic publication, "
            "bounded typed queries/SDK and recovery pass2298 complete native,130 frontend/build "
            "and41 distinct PG tests across four green profiles on293 application sources. "
            "Minimum UI and actual browser flow remain; next R11-S3. Earlier R30-S1 qualifies "
            "only its own283-source static build. R30/full G1 and existing overall platform "
            "limitations remain PARTIAL. Actual Linux/clean environment/cloud/sparse or engineering "
            "scale/real-data cutover/indefinite soak are unqualified. R12+ and later R30 release "
            "milestones S2-S4/X work have not started."
        )
    if line.startswith("| [R11]("):
        lines[i] = (
            "| [R11](prompts/R11-modal-production-backend.md) 质量与模态的正式计划、原生Worker和结果服务 "
            "| PARTIAL | R04, R07, R08 | [S2 note](implementation-notes/R11-S2.md), "
            "[receipt](../../backend/examples/native-completion/R11/S2/acceptance.json): Windows/local "
            "backend READY_FOR_REVIEW; real modal plan/adapter/child/quality/fenced publication/queries/SDK, "
            "spatial mesh and restore. 2298 complete native/130 frontend/build/41 distinct PG tests in "
            "four green profiles;293-source installed Worker/13 migrations match. Minimum UI/browser "
            "outstanding; next R11-S3 |"
        )
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
path = backend / "docs/native-advanced-3d.md"
content = path.read_text(encoding="utf-8")
heading, rest = content.split("\n", 1)
path.write_text(heading + "\n\n2026-11-06 current R11-S2 update: modal analysis is now an opt-in "
    "[production backend](modal-production.md), verified through real PG/frozen plan/isolated child/"
    "independent quality/atomic publication/query, installed Worker, spatial mesh and recovery. "
    "Spectrum and P-Delta production services remain unimplemented. Overall R11 is PARTIAL for "
    "minimum UI/browser acceptance. The dated local-only statements below record the earlier stages."
    "\n\n## Historical local/S1 record\n" + rest, encoding="utf-8")
path = backend / "docs/modal-quality.md"
content = path.read_text(encoding="utf-8")
start, remainder = content.split("`domain/modal.py` defines internal contracts", 1)
content = (
    "# R11: frozen inputs and independent modal quality\n\n"
    "R11-S2 integrates this gate into the opt-in [production backend](modal-production.md), "
    "including PG/frozen plans/isolated child/publication, typed queries/SDK and recovery. "
    "The existing local API/CLI also requires the gate. R11 remains PARTIAL for minimum UI "
    "and real browser acceptance. Component semantics below originated in S1.\n\n"
    "`domain/modal.py` defines typed modal contracts" + remainder
)
old = (
    "These are internal component contracts; public OpenAPI, generated web types,\n"
    "static plan/result schemas and database migrations are unchanged. Frozen input\n"
    "hashes are not production plan hashes or publication authority. A mesh reference\n"
    "must be resolved and authorized by the existing plan service in the later\n"
    "production integration; this component only checks its immutable lineage."
)
assert old in content
content = content.replace(old,
    "The public OpenAPI/contracts and generated web client now include modal types. "
    "Static data formats remain compatible and SQL migrations are unchanged. Frozen input "
    "hashes differ from plan hashes and confer no publication authority. The existing plan "
    "service resolves/authorizes mesh references; this component checks their immutable lineage.")
last = "Next R11 subphase must integrate these contracts"
assert last in content
content = content[:content.index(last)] + (
    "R11-S2 integrates these contracts into the verified plan/adapter/child/publisher and "
    "authorized queries/SDK. Next R11-S3 supplies the minimum request/result UI and actual "
    "browser verification; R12 adds full interaction. See the current production contract "
    "for the executed scope and frozen-mesh policy limits.\n"
)
path.write_text(content, encoding="utf-8")
print("Updated current R11 capability/status documents; retained historical S1 text")
