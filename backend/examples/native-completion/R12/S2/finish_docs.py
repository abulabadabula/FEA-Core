"""Publish a truthful selected-scope status only after the receipt is verified."""

import hashlib
import json
from pathlib import Path

out = Path(__file__).resolve().parent
root = out.parents[4]
r = json.loads((out / "acceptance.json").read_text(encoding="utf-8"))
assert r["subphase_status"] == "READY_FOR_REVIEW"
count = r["native"]["passed"]
summary = (
    f"R12 PARTIAL (2026-11-07): selected Windows/local R12-S2 compiled modal geometry "
    f"READY_FOR_REVIEW. New plans/results freeze actual physical node coordinates/DOFs, "
    f"FE/input/source identities and rigid links; the parent validates exact frozen mapping "
    f"and checksum. Bounded authorized no-store geometry API/SDK and the existing 3D viewer "
    f"support compiled rigid-end nodes and generated meshes. {count} complete ordinary native "
    f"tests, 152 frontend tests/build and eight distinct real-PG tests in five green profiles "
    f"pass, including two actual browser/installed-Worker/SDK flows, backup/restore/tombstone "
    f"and static-view regression. All 295 sources match the new installed wheel; 246 public "
    f"JSONs/293 web types are synchronized. All 2761 predecessor files, solver/vendor "
    f"sources, 13 migrations, locks and user GUI-plan bytes are preserved. Full mass-source/"
    f"contribution/coverage/dependency interaction and missing XYZ channels remain open. "
    f"R02 timing reliability, Linux/cloud/clean-machine execution, engineering scale and "
    f"full R30/G1 remain unqualified. Next R12-S3."
)


def prepend(relative, text):
    p = root / relative
    old = p.read_text(encoding="utf-8")
    assert text not in old, relative
    p.write_text(text + "\n\n" + old, encoding="utf-8")


link = "[S2 scope/evidence](../plans/native-completion-2026-11-01/implementation-notes/R12-S2.md)"
for name in ("backend/README.md", "backend/implementation-status.md"):
    prepend(name, summary + " See " + link + ". Earlier snapshots below are historical.")
constraint = (
    "2026-11-07 R12-S2: new modal plans/results freeze actual compiled geometry and "
    "physical DOF identities, FE/input/original-source mapping and rigid links. Child "
    "mapping/checksum must match the frozen plan before publication. Read through the "
    "authorized private/no-store bounded modal-geometry route; never compile substitute "
    "geometry in a query or in JS. Legacy headers without mappings retain only strict "
    "source-node fallback. Missing XYZ channels remain refused. Reauthorize probes and "
    "clear stale views on cancellation/failure/revocation/deletion. Geometry is not a "
    "static result or physical displacement. No new artifact, migration, queue, dependency "
    "or numerical-kernel change. Overall R12 remains PARTIAL; next full mass/contribution/"
    "coverage/dependency interaction. See " + link + "."
)
for name in ("backend/Agent.md", "backend/Architecture.md"):
    prepend(name, constraint)
contract = (
    "R12-S2 update (2026-11-07): the selected Windows compiled/generated modal viewer "
    "is READY_FOR_REVIEW. New FrozenModalInput stores metre/global compiled nodes, "
    "physical DOFs, FE/input/source elements and rigid links. ModalResultHeader stores "
    "the validated geometry plus a portable checksum, without new artifact references. "
    "GET /results/{result_id}/modal-geometry and SDK.modal_geometry return bounded, "
    "authorized private/no-store metadata with full result/job/revision/plan/attempt and "
    "mesh/implementation/raw lineage. Geometry and checksum are both optional only for "
    "legacy publications; null responses never trigger recompilation. The client checks "
    "SHA-256, exact identities/DOFs and complete mode pagination before rendering actual "
    "compiled nodes/FE edges/rigid links. Missing XYZ channels remain unavailable; no "
    "zero fill, FE interpolation or physical-displacement interpretation. Source/FE "
    "mapping and generated-node probes are visible in the existing left workflow. "
    "Full mass/contribution/coverage/dependency interaction remains pending. See "
    "[S2 note](../../plans/native-completion-2026-11-01/implementation-notes/R12-S2.md). "
    "Earlier S1 limitations below describe that historical increment."
)
for name in ("backend/docs/modal-production.md", "backend/docs/native-advanced-3d.md"):
    prepend(name, contract)
prepend("frontend/README.md", summary + " See " + link + ".")
prepend("plans/native-completion-2026-11-01/implementation-notes/R12.md",
        "Current update (2026-11-07): R12-S2 selected Windows/local compiled/generated "
        "geometry is READY_FOR_REVIEW; overall R12 remains PARTIAL. See [S2 note](R12-S2.md) "
        "and [receipt](../../../backend/examples/native-completion/R12/S2/acceptance.json). "
        "Next R12-S3: mass/contribution/coverage/dependency UI. The S1 text below is preserved "
        "as a historical scope and test record.")
p = root / "plans/native-completion-2026-11-01/EXECUTION_STATUS.md"
lines = p.read_text(encoding="utf-8").splitlines()
for i, line in enumerate(lines):
    if i < 5 and "2026-11-06" in line:
        lines[i] = line.replace("2026-11-06", "2026-11-07")
    if line.startswith("Current work:"):
        lines[i] = "Current work: " + summary
    elif line.startswith("| [R12]"):
        cells = line.split("|")
        cells[-2] = (
            " [S2 note](implementation-notes/R12-S2.md), "
            "[receipt](../../backend/examples/native-completion/R12/S2/acceptance.json): "
            f"S2 READY_FOR_REVIEW; authoritative compiled/mesh/rigid-link mapping and guarded "
            f"viewer. {count} complete native, 152 frontend/build, eight distinct PG tests "
            "in five green profiles including rigid/mesh browser, restore and static viewer. "
            "295 installed sources. Full mass/contribution/coverage/dependency interaction "
            "and missing XYZ channels remain; next R12-S3 "
        )
        lines[i] = "|".join(cells)
p.write_text("\n".join(lines) + "\n", encoding="utf-8")
p = root / "plans/native-completion-2026-11-01/implementation-notes/R12-S2.md"
s = p.read_text(encoding="utf-8").replace(
    "Selected Windows/local compiled-geometry increment; verification in progress.",
    "Selected Windows/local compiled-geometry increment READY_FOR_REVIEW.")
s += ("\nThe initial complete native trial had 2314 passes and one failure: an older "
      "synthetic mesh binding supplied no FE map. The corrected fixture supplies its "
      "explicit compiled/input/source mapping, retains the source/compiled revision checks, "
      "and now also asserts rejection of an empty map. Its targeted check passed before "
      "the separate final complete green run. Both trials are retained.\n")
s = s.replace("Final validation and receipt links will be recorded after all selected checks finish.",
    f"Final checks: {count} complete ordinary native tests passed on frozen source with zero "
    "vendor imports; 152 frontend tests/local build, Ruff/format, strict Windows/Linux "
    "type checking (Linux runtime not run), 293 generated types, and the 295-source/34-"
    "distribution installed audit passed. Eight distinct real-PG tests passed across five "
    "independent green profiles. Rigid-end and generated-mesh browsers verify authoritative "
    "coordinates, display pose/playback, exact installed-SDK probes, reload/server-job "
    "restore, edited-current-source isolation, cancellation and deleted-result cleanup. "
    "Geometry also survives backup/restore with credential rotation; tombstones deny reads. "
    "The existing static viewer regression passes. Successful clusters stopped and their "
    "fresh data was removed; failed trials remain. All 2761 predecessor receipts, native/"
    "vendor solver sources, locks, 13 migrations and the user GUI plan are unchanged. "
    "246 public JSONs/293 web types are synchronized. "
    "[Acceptance receipt](../../../backend/examples/native-completion/R12/S2/acceptance.json).")
p.write_text(s, encoding="utf-8")
p = root / "plans/native-completion-2026-11-01/development-log.md"
p.write_text(p.read_text(encoding="utf-8") + "\n## 2026-11-07 - R12-S2 completion\n\n" + summary +
             "\n\nThe failed immutable-result fixture trial remains; no trigger, solver tolerance "
             "or frozen execution budget was relaxed.\n", encoding="utf-8")
p = root / "backend/development-log.md"
p.write_text(p.read_text(encoding="utf-8") + "\n## 2026-11-07 - R12-S2 compiled geometry\n\n" +
             summary + "\n", encoding="utf-8")
doc_paths = ["backend/README.md", "backend/implementation-status.md", "backend/Agent.md",
             "backend/Architecture.md", "backend/development-log.md", "backend/docs/modal-production.md",
             "backend/docs/native-advanced-3d.md", "frontend/README.md",
             "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
             "plans/native-completion-2026-11-01/implementation-notes/R12.md",
             "plans/native-completion-2026-11-01/implementation-notes/R12-S2.md",
             "plans/native-completion-2026-11-01/development-log.md"]
(out / "documentation-checksums.json").write_text(json.dumps({
    p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in doc_paths
}, indent=2) + "\n", encoding="utf-8")
(out / "artifact-map.json").write_text(json.dumps({
    p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
    for p in sorted(out.rglob("*")) if p.is_file() and p.name != "artifact-map.json"
}, indent=2) + "\n", encoding="utf-8")
print(summary)
