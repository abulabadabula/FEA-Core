Current update (2026-11-07): R12-S2 selected Windows/local compiled/generated geometry is READY_FOR_REVIEW; overall R12 remains PARTIAL. See [S2 note](R12-S2.md) and [receipt](../../../backend/examples/native-completion/R12/S2/acceptance.json). Next R12-S3: mass/contribution/coverage/dependency UI. The S1 text below is preserved as a historical scope and test record.

# R12 — mass and modal UI (PARTIAL)

2026-11-06. Selected Windows/local R12-S1 **READY_FOR_REVIEW**. This client-only increment uses the qualified R11-S3 backend. Overall R12 remains **PARTIAL**.

The existing 3D viewport now has a distinct normalized modal nodal wireframe.
It draws the selected result's frozen revision and published nodal translations,
with straight connectivity edges. It performs no beam/shell interpolation, FE
recovery or static-displacement conversion. Gray lines show frozen connectivity;
purple lines and points show the display pose. The current editable model can
change without changing this geometry, and an older-revision warning remains.

The left analysis panel selects the mode and loads its complete physical DOF
rows before showing geometry. The loader verifies result/mode/revision and full
provenance, sequential offsets/indices, unique node/DOF pairs, finite values,
translation `1`/rotation `1/m`, and the declared normalization. Limits are six
pages, 1000 rows and 1 MiB per page, 6000 rows/6 MiB overall, 20-second loading,
1000 source nodes and 2000 elements. Failed, partial, malformed or stale reads
produce no partial view. Missing XYZ channels are not filled with zero.

Display amplitude is a percentage of the frozen model span. Phase and playback
rate are explicitly display controls, separate from frequency and physical
response time. Transient updates use the existing Three.js animation loop and
disposable float32 GPU buffers; original float64 rows are retained. Camera fit
covers both signs of the display envelope. Playback pauses on panel closure or
tab hiding. Cancel, mode/result/identity changes, failed reads and unmount abort
requests, clear probes and stop the old view. Reload and server-job restoration
require an explicit new view load rather than trusting cached result arrays.

Exact node probes perform a fresh authorized mode read and show original
float64 amplitudes. No static `ResultField`, static viewer, export, queue,
backend schema, numerical algorithm, migration or dependency was added.
The existing installed R11-S3 native+SDK wheel is reused and its application
source bytes are checked against the current development tree.

The selected viewer is limited to **source geometry with complete XYZ rows**.
Generated meshes and unmapped compiled nodes are closed. The first connected
wall trial published a genuine modal result but failed to plot because its
rigid zones introduce `rigidface:...` nodes absent from the saved source model.
The guarded refusal is retained and given the explicit
`MODAL_VIEW_COMPILED_GEOMETRY_UNAVAILABLE` code. This fixture is kept as a
negative view test with real SDK/table reads; its physical features are not
removed to manufacture a positive result. A separate plain thick-shell source
tests the positive shell path. The tip and floor positive browser flows precede
only this refusal-code/message refinement; their healthy rendering logic is
unchanged, with the final build and unit tests covering the complete source.

R12 follow-up remains: full Define/mass-source interaction and contribution
tracing, explicit coverage criteria, reusable frozen modal dependency selection,
and compiled/generated mesh and additional formulation mapping. Existing kernel
limits, R02 cold-start/long-session reliability, actual Linux/cloud/clean-machine
runtime, engineering scale, R13+, and full R30/G1 are unqualified.

Evidence is under `backend/examples/native-completion/R12/S1/`. Initial type and
Node module-resolution failures were fixed; the unexpected wall refusal and its
failed browser receipt remain alongside the final selected profiles.

## Final checks

- 45 targeted native protocol/quality/import/fixture tests passed with source frozen and no vendor imports; this is not a new full numerical run.
- 147 frontend tests, TypeScript/local production build, Ruff/format and generated-type checks passed.
- Five distinct real-PG browser cases pass in independent profiles; each successful cluster stopped and its data was removed. Tip/floor/shell phases, mode switching, SDK exact probes, cancellation, panel pause, reload/history and deleted-result cleanup pass. The rigid-face case verifies explicit refusal; it is not counted as a positive rendering case.
- Fresh installed audit verifies the unchanged 293-source, 34-distribution R11-S3 native+SDK package. Its matching 2304-test full numerical receipt remains the backend baseline.
- All 2691 predecessor receipts, contracts, migrations, locks and the user's GUI plan are unchanged.

[Acceptance receipt](../../../backend/examples/native-completion/R12/S1/acceptance.json). Next R12-S2: authoritative compiled/generated modal geometry and the remaining mass-source, contribution/coverage and frozen dependency interfaces.
