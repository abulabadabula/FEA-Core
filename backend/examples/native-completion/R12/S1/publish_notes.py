"""Publish the selected client scope after its evidence gates pass."""

import json
from pathlib import Path

out = Path(__file__).resolve().parent
backend = out.parents[3]
root = backend.parent
plans = root / "plans/native-completion-2026-11-01"
r = json.loads((out / "acceptance.json").read_text(encoding="utf-8"))
assert r["status"] == "PARTIAL" and r["subphase_status"] == "READY_FOR_REVIEW"
n = r["native"]["passed"]
summary = (
    f"R12 PARTIAL (2026-11-06): selected Windows/local R12-S1 modal nodal viewer READY_FOR_REVIEW. "
    "Frozen source geometry, full-mode pagination, display amplitude/phase/playback, cancellation "
    "and reauthorized float64 probes are implemented in the existing 3D viewport. "
    f"{n} targeted native checks, 147 frontend tests/build and five distinct real-PG browser "
    "profiles pass: tip mass, diaphragm floor and plain thick shell render; compiled rigid-end "
    "geometry is explicitly refused with genuine SDK/table reads; the 3D static viewer still passes. "
    "All 293 backend sources match the existing R11-S3 installed wheel and its 2304-test full "
    "native receipt; that unchanged full suite was not rerun. All 2691 predecessor evidence "
    "files, 242 public JSONs, 13 migrations, locks and user GUI-plan bytes are preserved. "
    "Generated/compiled geometry mapping, missing XYZ channels, full mass-source/contribution/"
    "coverage/dependency interaction remain open for R12-S2. R02 timing reliability, actual "
    "Linux/cloud/clean-machine runtime, engineering scale and full R30/G1 remain unqualified."
)


def read(p):
    return p.read_text(encoding="utf-8")


def write(p, value):
    p.write_text(value, encoding="utf-8")


p = plans / "implementation-notes/R12.md"
s = read(p).replace(
    "2026-11-06. R12-S1 validation is in progress. This is a client-only increment on\n"
    "the qualified R11-S3 backend. Overall R12 remains **PARTIAL**.",
    "2026-11-06. Selected Windows/local R12-S1 **READY_FOR_REVIEW**. This client-only "
    "increment uses the qualified R11-S3 backend. Overall R12 remains **PARTIAL**.")
s += (f"\n## Final checks\n\n- {n} targeted native protocol/quality/import/fixture tests "
      "passed with source frozen and no vendor imports; this is not a new full numerical run.\n"
      "- 147 frontend tests, TypeScript/local production build, Ruff/format and generated-type checks passed.\n"
      "- Five distinct real-PG browser cases pass in independent profiles; each successful "
      "cluster stopped and its data was removed. Tip/floor/shell phases, mode switching, SDK "
      "exact probes, cancellation, panel pause, reload/history and deleted-result cleanup pass. "
      "The rigid-face case verifies explicit refusal; it is not counted as a positive rendering case.\n"
      "- Fresh installed audit verifies the unchanged 293-source, 34-distribution R11-S3 "
      "native+SDK package. Its matching 2304-test full numerical receipt remains the backend baseline.\n"
      "- All 2691 predecessor receipts, contracts, migrations, locks and the user's GUI plan are unchanged.\n\n"
      "[Acceptance receipt](../../../backend/examples/native-completion/R12/S1/acceptance.json). "
      "Next R12-S2: authoritative compiled/generated modal geometry and the remaining mass-source, "
      "contribution/coverage and frozen dependency interfaces.\n")
write(p, s)
p = plans / "EXECUTION_STATUS.md"
lines = read(p).splitlines()
for i, line in enumerate(lines):
    if line.startswith("Current work:"):
        lines[i] = "Current work: " + summary
    elif line.startswith("| [R12]"):
        lines[i] = ("| [R12](prompts/R12-modal-mass-ui.md) 质量源、模态设置与振型结果前端闭环 "
            "| PARTIAL | R09, R11 Windows/source-mesh subset | "
            "[R12 note](implementation-notes/R12.md), "
            "[S1 receipt](../../backend/examples/native-completion/R12/S1/acceptance.json): "
            f"S1 READY_FOR_REVIEW; normalized nodal wireframe/playback and authorized probes. {n} "
            "targeted native, 147 frontend/build, five distinct PG/browser cases including "
            "three modal plots, compiled-node refusal and static viewer. Backend 293 sources "
            "unchanged/audited. Full mass/contribution/coverage/dependency and compiled/mesh "
            "geometry mapping remain; next R12-S2 |")
write(p, "\n".join(lines) + "\n")
for name in ("README.md", "implementation-status.md"):
    p = backend / name
    write(p, summary + " See [R12 scope](../plans/native-completion-2026-11-01/implementation-notes/R12.md) "
          "and [S1 evidence](examples/native-completion/R12/S1/acceptance.json).\n\n"
          "Previous R11-S3 snapshot:\n\n" + read(p))
p = root / "frontend/README.md"
write(p, "R12-S1 (2026-11-06): select a published mode under Save & Analyze / Normalized modal "
      "shape view and load its complete source-mesh nodal wireframe. Display amplitude/phase/"
      "playback never changes numerical values or represents physical response time. Exact "
      "probes reauthorize. Cancel, failed reads and job/identity changes clear the old view; "
      "closing the panel pauses playback. Reload requires a new view load. Generated meshes, "
      "unmapped compiled nodes (including rigid end faces) and missing XYZ channels are "
      "explicitly unavailable; table/SDK access remains. The selected Windows scope passes "
      "147 frontend tests/build and five PG browser cases. Overall R12 stays PARTIAL. "
      "See [R12 notes](../plans/native-completion-2026-11-01/implementation-notes/R12.md).\n\n" + read(p))
p = backend / "docs/native-advanced-3d.md"
write(p, "2026-11-06 current R12-S1 update: R11-S3 production backend and minimum UI are verified "
      "for their bounded Windows/local scope. The client now has a qualified source-mesh modal "
      "nodal wireframe/playback and reauthorized exact probes; generated/compiled rigid-face "
      "mapping and full R12 mass-source/dependency interactions remain PARTIAL. Numerical "
      "sources and limits are unchanged. See [R12 notes](../../plans/native-completion-2026-11-01/implementation-notes/R12.md).\n\n"
      "Historical R11-S2/local records:\n\n" + read(p))
p = backend / "docs/modal-production.md"
write(p, "R12-S1 viewer update (2026-11-06): the 3D analysis panel can load a complete mode "
      "and draw its frozen source nodal wireframe with display-only amplitude, phase and "
      "playback. Exact probes reauthorize and retain float64 values. Straight edges do not "
      "interpolate FE shapes. Generated meshes, unmapped compiled nodes/rigid faces and "
      "missing XYZ channels remain unavailable for plotting. These limits do not disable "
      "the real modal tables or SDK. No backend contract, mathematical method or solver "
      "budget changed. See [selected scope](../../plans/native-completion-2026-11-01/implementation-notes/R12.md).\n\n" + read(p))
constraint = ("2026-11-06 R12-S1 client constraints: modal view geometry comes from the frozen "
    "job revision plus a complete, bounded, provenance-checked mode. No static ResultField "
    "conversion, invented XYZ channels, FE interpolation or client reimplementation of "
    "compiled rigid-node geometry. Refuse unknown compiled/mesh nodes until authoritative "
    "mapping exists. Keep float64 probes separate from float32 display buffers; reauthorize "
    "probes and clear stale views on failed/cancelled/scope-changing reads. Playback/phase "
    "are display controls. Overall R12 remains PARTIAL; see "
    "[R12 note](../plans/native-completion-2026-11-01/implementation-notes/R12.md).\n\n")
for name in ("Agent.md", "Architecture.md"):
    p = backend / name
    write(p, constraint + read(p))
for p in (plans / "development-log.md", backend / "development-log.md"):
    with p.open("a", encoding="utf-8") as stream:
        stream.write("\n## 2026-11-06 - R12-S1 completion\n\n" + summary + "\n\n"
            "Retained the initial Node import/type failures and the genuine rigid-face "
            "mapping refusal. No source features, physical DOFs or numerical assertions "
            "were removed to produce a plot. The selected refusal is verified with real "
            "SDK/table reads, and a separate plain thick-shell case verifies rendering.\n")
print(summary)
