"""Update current scope only after the final acceptance receipt exists."""

import json
from pathlib import Path

backend = Path(__file__).resolve().parents[4]
root = backend.parent
out = Path(__file__).parent
receipt = json.loads((out / "acceptance.json").read_text(encoding="utf-8"))
assert receipt["status"] == "READY_FOR_REVIEW"
native = receipt["ordinary"]["passed"]
web = receipt["frontend"]["pass"]
summary = (
    f"R11-S3 Windows/local minimum modal UI READY_FOR_REVIEW (2026-11-06). Explicit "
    "SI mass inputs, undoable source mapping, frozen review/submission, typed published-result "
    "routing, frequency/mass/quality tables and bounded normalized shapes are implemented. "
    f"Final source passes {native} complete native tests, {web} frontend tests/build and 15 "
    "distinct real-PG tests in five independently green profiles, including actual modal and "
    "static browser flows, installed Worker/TCP SDK and failure/revocation paths. The 293-source "
    "noneditable wheel matches development; 13 migrations, 34 installed distributions, "
    f"{receipt['public_json_files']} public JSONs and {receipt['web_types']} web types are audited. "
    "All 2547 predecessor evidence files, numerical kernels, vendor interfaces, locks and user "
    "GUI-plan bytes are preserved. Trial failures and bounded timing changes are retained; "
    "R02 cold-start/long-session reliability remains PARTIAL. Next R12 full mass-source "
    "interaction and shape animation; actual Linux/cloud/clean-machine/sparse or engineering "
    "scale and full R30/G1 remain unqualified."
)


def load(path):
    return path.read_text(encoding="utf-8")


def save(path, value):
    path.write_text(value, encoding="utf-8")


for name in ("README.md", "implementation-status.md"):
    p = backend / name
    save(p, summary + " See [S3 scope/evidence](../plans/native-completion-2026-11-01/implementation-notes/R11-S3.md), "
         "[modal contract](docs/modal-production.md) and [receipt](examples/native-completion/R11/S3/acceptance.json)."
         "\n\nHistorical R11-S2 snapshot (superseded above):\n\n" + load(p))

plans = root / "plans/native-completion-2026-11-01"
p = plans / "EXECUTION_STATUS.md"
lines = load(p).splitlines()
for index, line in enumerate(lines):
    if line.startswith("Current work:"):
        lines[index] = "Current work: " + summary
    elif line.startswith("| [R11]"):
        lines[index] = (
            "| [R11](prompts/R11-modal-production-backend.md) 质量与模态的正式计划、原生Worker和结果服务 "
            "| READY_FOR_REVIEW | R04, R07, R08 Windows/local bounded subset | "
            "[S3 note](implementation-notes/R11-S3.md), "
            "[receipt](../../backend/examples/native-completion/R11/S3/acceptance.json): "
            f"minimum 3D modal UI/source/history/frozen plans/typed tables and shapes; {native} complete native, "
            f"{web} frontend/build, 15 distinct PG tests in five green profiles including two actual "
            "browser flows. 293-source installed wheel audited. R02 timing/reliability and R12 full "
            "interaction/animation remain; next R12 |"
        )
save(p, "\n".join(lines) + "\n")
p = plans / "implementation-notes/R11.md"
old, rest = load(p).split("## Historical R11-S1 record", 1)
save(p, "# R11 - bounded native modal production (Windows/local READY_FOR_REVIEW)\n\n" + summary
     + " See [S3 details](R11-S3.md).\n\n## Historical R11-S2 summary\n\n"
     + old.split("\n", 1)[1].strip() + "\n\n## Historical R11-S1 record" + rest)
p = plans / "implementation-notes/R11-S3.md"
s = load(p).replace(
    "2026-11-06. Validation is in progress; the final receipt is recorded below when\n"
    "the selected Windows/local checks finish. S1/S2 receipts remain historical.",
    "2026-11-06. Selected Windows/local bounded scope **READY_FOR_REVIEW**. "
    "S1/S2 receipts remain historical.")
s += (f"\n## Final validation\n\n- {native} complete ordinary native tests passed in "
      f"{receipt['ordinary']['duration_seconds']:.2f}s, source frozen; five historical vendor cases "
      "deselected and seven files excluded before import, with no vendor modules loaded.\n"
      f"- {web} frontend tests and local production build passed. Strict win32/Linux type targets "
      "pass on 293 sources; actual Linux execution remains untested. Ruff and formatting pass.\n"
      "- 15 distinct real PostgreSQL 17.11 tests passed in five independent profiles: modal "
      "browser 1, modal read/publication 5, SDK/installed Worker 2, failure guards 5, static "
      "browser/pagination 2. Each green cluster stopped and its data was removed.\n"
      "- Installed wheel/source/migrations and 34-distribution native+SDK environment match; "
      "no dependency or numerical kernel changes.\n"
      "- All 2547 predecessor files, 13 migrations, locks and the user GUI plan remain byte-identical.\n\n"
      "[Acceptance receipt](../../../backend/examples/native-completion/R11/S3/acceptance.json). "
      "Current source is qualified for this bounded Windows/local scope; no new full-release, "
      "performance, platform or R12 animation qualification is implied.\n")
save(p, s)

p = backend / "docs/modal-production.md"
s = load(p)
s = "# Bounded native modal backend and minimum 3D UI\n\n" + summary + "\n\n" + s[s.index("## Minimum 3D client workflow"):]
save(p, s)
p = root / "frontend/README.md"
save(p, "R11-S3 (2026-11-06): the existing 3D Tools / Save & Analyze panel now supports explicit "
     "modal mass inputs, apply/remove/undo/redo, saved revisions, frozen modal review and typed "
     "frequency/mass/quality/normalized-shape tables. Results restore by published analysis type "
     "and retain frozen provenance; refresh requires signing in again. The selected Windows/local "
     f"flow passes {web} frontend tests/build and actual modal/static browser regressions. "
     "Full mass-source interaction and animated shapes remain R12. See "
     "[modal workflow](../backend/docs/modal-production.md) and "
     "[S3 evidence](../plans/native-completion-2026-11-01/implementation-notes/R11-S3.md).\n\n" + load(p))
constraint = (
    "2026-11-06 R11-S3 constraints: preserve optional 3D `model.modalAnalysis` in source/history/"
    "import/export and validate explicit SI mass references. Never infer mass or gravity, strip "
    "canonical dynamic definitions, or override an approved mesh compiler policy. Use the "
    "authorized no-store result descriptor and frozen provenance for result routing; modal shapes "
    "have translation unit 1 and rotation unit 1/m, never physical static displacement. Keep "
    "existing queues, retry keys and UI layout; failed reads/job changes clear stale amplitudes. "
    "Selected Windows/local minimum UI is verified; R02 reliability/R12 full animation and other "
    "platform/scale qualifications remain open. See [modal contract](docs/modal-production.md).\n\n"
)
for name in ("Agent.md", "Architecture.md"):
    p = backend / name
    save(p, constraint + load(p))
for p in (plans / "development-log.md", backend / "development-log.md"):
    with p.open("a", encoding="utf-8") as stream:
        stream.write("\n## 2026-11-06 - R11-S3 completion\n\n" + summary + "\n\n"
            "The early browser mount/re-login/error-code expectations and the over-restricted "
            "permission fixture were corrected; failed runs, deadline differences and retained "
            "clusters are documented, never counted as green. Final evidence namespace is "
            "R11/S3; S1/S2 maps and finalizers were not rerun.\n")
print(summary)
