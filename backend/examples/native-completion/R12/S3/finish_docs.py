"""Update current scope only after verified acceptance; preserve historical notes."""

import hashlib
import json
from pathlib import Path

out = Path(__file__).resolve().parent
root = out.parents[4]
r = json.loads((out / "acceptance.json").read_text(encoding="utf-8"))
assert r["status"] == r["subphase_status"] == "READY_FOR_REVIEW"
count = r["native"]["passed"]
summary = (
    f"R12 READY_FOR_REVIEW for the selected bounded Windows/local workflow (2026-11-07). "
    f"R12-S3 adds Define/analysis mass and mode controls, explicit optional directional "
    f"coverage with warn/reject publication policy, paged frozen mass contributions and "
    f"server-verified modal references. R12-S1/S2 wireframe/playback/compiled mesh and rigid "
    f"geometry remain verified. {count} complete ordinary native tests, 157 frontend tests/"
    f"local build and eight distinct real-PG tests in four green profiles pass, including "
    f"installed-Worker/SDK browser, generated-mesh regression and backup/restore. All 296 "
    f"application sources match the release wheel; 256 public JSONs/303 web types are "
    f"synchronized. All 4077 pre-existing example/evidence files, solver/vendor sources, "
    f"13 migration Python files, locks and user GUI-plan bytes are preserved. Missing XYZ/"
    f"unverified formulation channels retain explicit view refusal. R02 timing reliability, "
    f"actual Linux/cloud/clean-machine runtime, engineering scale and full R30/G1 remain "
    f"unqualified. Spectrum/time-history consumer execution belongs to R14/R15; consumers "
    f"must reauthorize and verify actual frozen target parameters. Next R13."
)
changed = []


def prepend(relative, text):
    p = root / relative
    old = p.read_text(encoding="utf-8")
    assert text not in old
    p.write_text(text + "\n\n" + old, encoding="utf-8")
    changed.append(relative)


backend_link = "[S3 scope/evidence](../plans/native-completion-2026-11-01/implementation-notes/R12-S3.md)"
for name in ("backend/README.md", "backend/implementation-status.md", "frontend/README.md"):
    prepend(name, summary + " See " + backend_link + ". Earlier snapshots below are historical.")
constraint = (
    "2026-11-07 R12-S3: freeze modal dependency hash and explicit optional coverage policy "
    "before execution. Preserve source mass definitions, SI units and mass/projection/"
    "density checks. Coverage is a business publication criterion over independently "
    "verified mass ratios, separate from numerical quality. Parent/child mass evidence "
    "must match frozen hashes/contributions; reject policy never publishes an insufficient "
    "result. Read frozen context/contributions through private/no-store bounded queries. "
    "Verify references on the server against actual target revision/input/hash lineage "
    "and current source fingerprint; a returned reference is not authorization for future "
    "operations. R14/R15 must reauthorize and recheck actual frozen parameters on use. "
    "Draft/source/job/identity changes and failed reads invalidate client verification; "
    "failed protected reads clear modal geometry. Never infer g/mass or missing channels. "
    "No solver kernel, tolerance, migration, queue, artifact or dependency changed. " + backend_link + "."
)
for name in ("backend/Agent.md", "backend/Architecture.md"):
    prepend(name, constraint)
contract = (
    "R12-S3 Windows/local update (2026-11-07): READY_FOR_REVIEW for the bounded mass/modal "
    "workflow. ModalInput.coverage is optional and requires explicit directions, minimum "
    "captured/accessible ratio and warn/reject action. FrozenModalInput records the physical "
    "modal dependency hash. New ModalResultHeader mass evidence stores validated input, "
    "hashes, contributions and assessment within existing header/output budgets. GET "
    "modal-context, POST modal-contributions and POST modal-reference reuse the authorized "
    "result service and typed clients. Responses are private/no-store and bounded to 1 MiB; "
    "trace pages have at most 200 rows (UI 100). Plan review displays 50 records at a time. "
    "Legacy missing context remains explicitly unavailable without recompilation. Reference "
    "verification checks revision, input, mass/dependency/compiled/mesh/implementation hashes "
    "and current backend source. Historical reads remain possible after implementation "
    "changes, while reference verification rejects reuse. Define > Modal mass and modes "
    "opens the existing left workflow; source history and frozen density/FE identities "
    "remain separate from current edits. Numerical quality and coverage warnings are "
    "distinct. No spectrum/history execution is added; future consumers must verify actual "
    "frozen target parameters and authorization on every use. See "
    "[S3 note](../../plans/native-completion-2026-11-01/implementation-notes/R12-S3.md). "
    "Earlier S1/S2 limitations below describe historical increments."
)
for name in ("backend/docs/modal-production.md", "backend/docs/native-advanced-3d.md"):
    prepend(name, contract)
prepend("plans/native-completion-2026-11-01/implementation-notes/R12.md",
        "Current update (2026-11-07): R12-S3 and the combined bounded Windows/local R12 "
        "workflow are READY_FOR_REVIEW. See [S3 note](R12-S3.md) and "
        "[receipt](../../../backend/examples/native-completion/R12/S3/acceptance.json). "
        "Next R13. Older S1/S2 notes below are preserved as historical scope/evidence.")
p = root / "plans/native-completion-2026-11-01/EXECUTION_STATUS.md"
lines = p.read_text(encoding="utf-8").splitlines()
for i, line in enumerate(lines):
    if line.startswith("Current work:"):
        lines[i] = "Current work: " + summary
    elif line.startswith("| [R12]"):
        cells = line.split("|")
        cells[2] = " READY_FOR_REVIEW "
        cells[-2] = (f" [S3 note](implementation-notes/R12-S3.md), "
                     "[receipt](../../backend/examples/native-completion/R12/S3/acceptance.json): "
                     f"bounded Windows/local mass/coverage/contribution/reference workflow; "
                     f"{count} complete native, 157 frontend/build, eight distinct PG tests "
                     "in four green profiles, including two real browsers, SDK and restore. "
                     "296 installed sources. R02/platform/scale limits remain; next R13 ")
        lines[i] = "|".join(cells)
p.write_text("\n".join(lines) + "\n", encoding="utf-8")
changed.append(p.relative_to(root).as_posix())
p = root / "plans/native-completion-2026-11-01/implementation-notes/R12-S3.md"
s = p.read_text(encoding="utf-8").replace(
    "Verification in progress for the selected Windows/local bounded workflow.",
    "READY_FOR_REVIEW for the selected Windows/local bounded workflow. The three R12 increments qualify this declared scope.")
s = s.replace("Final counts and acceptance receipt will be added after the complete frozen native run and browser checks.",
              f"Final checks: {count} complete ordinary native tests on frozen current source, "
              "zero vendor imports; 157 frontend tests/local build; eight distinct real-PG "
              "tests across four green profiles; strict Windows/Linux type checks (Linux "
              "execution not run), Ruff/format, 303 generated web types and 296-source/"
              "34-distribution installed release audit. Successful clusters stopped and "
              "their disposable data was removed; the failed trial remains. All 4077 "
              "pre-existing example/evidence files, native/vendor solver sources, 13 migration "
              "Python files, locks and user GUI plan are unchanged. "
              "[Acceptance receipt](../../../backend/examples/native-completion/R12/S3/acceptance.json).")
p.write_text(s, encoding="utf-8")
changed.append(p.relative_to(root).as_posix())
for relative in ("backend/development-log.md", "plans/native-completion-2026-11-01/development-log.md"):
    p = root / relative
    p.write_text(p.read_text(encoding="utf-8") + "\n## 2026-11-07 - R12-S3 completion\n\n" + summary +
                 "\n\nThe initial fixture/schema trial and frontend compatibility/fixture failures "
                 "remain in S3 evidence. No numerical tolerance or execution timeout was relaxed.\n", encoding="utf-8")
    changed.append(relative)
(out / "documentation-checksums.json").write_text(json.dumps({
    p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in changed
}, indent=2) + "\n", encoding="utf-8")
(out / "artifact-map.json").write_text(json.dumps({
    p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
    for p in sorted(out.rglob("*")) if p.is_file() and p.name != "artifact-map.json"
}, indent=2) + "\n", encoding="utf-8")
print(summary)
