# R17 restricted axial model

2026-11-14. READY_FOR_REVIEW for bounded Windows/local canonical axial-only scope. Bounded failed-state summaries implemented; current backend73/frontend6/actual integration5 checks pass in separate runs, and local build passes;476 types/head0026; see the [R17 evidence audit](../../plans/native-completion-2026-11-01/implementation-notes/R17-acceptance-audit.md). Historical generation descriptions below state the chosen physical model.

## Physical definition

The standalone UnilateralInput remains a fixed-geometry, small-strain3D axial network with explicit EA, translational supports and nodal-force cases. Rotations are absent from that standalone formulation by definition.

The new canonical bridge uses the explicitly requested idealization axial_only_from_eb_geometry/1. It uses frozen source EB endpoints and E*A, preserving the original canonical section, geometry and loads as source data. It is an analysis definition, not an implicit one-way bending property on a frame. Flexural/torsional properties do not participate in this explicit axial model. Source node/member IDs, revision/compiler/implementation hashes and every original source DOF are retained in the receipt.

The canonical bridge requires zero RX/RY/RZ restraints already explicitly present in the frozen compiler DOF map. It refuses a free original rotation, nonzero movement, MPC, offset/rigid-end region, release, modifier, shell or mixed formulation. It never removes a free DOF or adds a support. Original restrained rotations appear as zero displacement/action in the mapped result. All translations remain present and singular active networks refuse execution. Profile:2–200 original nodes,1–1000 original members and1–300 free translations.

## Loads, mass and geometry

All original source members need explicit bilateral/tension_only/compression_only assignments. Canonical case DAG expansion combines nodal LOADS only. Every selected case/combination starts with an independent all-active trial state; nonlinear responses are never superposed.

Selected member/body/surface loads, nonzero nodal moments and any participating nonzero self-weight multiplier are rejected. Mass definitions remain preserved source data and are explicitly unused in this static analysis. No inferred self-weight, mass, equivalent member loads, P-Delta coupling, contact or cable geometry is provided.

## State iteration and quality

Each trial assembles the current axial active tangent. Extension beyond the user tolerance activates the admitted force direction or deactivates its opposite. Within the extension band, retain the previous state. Accept only when the set is unchanged, the selected active tangent passes the scaled1e12 condition gate, free-node force residual and one-way force admissibility satisfy the explicit force tolerance. Repeated trial sets, singular/ill-conditioned tangent and iteration exhaustion refuse the entire result. No weak springs or clipped global DOFs.

History records trial_active and resulting active flags, iteration and residual. Member extension, signed axial force and source identity remain queryable in the typed numerical receipt. Final verification independently accumulates nodal forces and checks axial compatibility, support recovery, sign/state admissibility, active-tangent spectrum and transition continuity. This checks the selected final branch; it does not prove global uniqueness/stability of all possible unilateral branches. Independent single/paired/piecewise analytical equilibrium and mechanism benchmarks now pass for the recorded cases. Global unilateral uniqueness and genuine multi-set cycling are not qualified.

## Integration status

Local InelasticRequest.unilateral_statics and the OS-isolated unilateral_canonical child are wired. A project unilateralAnalysis definition persists through existing project JSON, revision metadata and undo/redo. Referenced member deletion and geometry topology operations are guarded; new unassigned members are not guessed into the analysis and numerical execution requires complete coverage.

Durable queue admission/fenced publication and HTTP state/DOF/transition queries now pass actual two-case native Worker publication and mechanism refusal (2 checks67.85s). Independent numerical/quality/canonical-refusal baseline passes21 checks19.46s. This does not qualify every platform or the whole repository. No vendor FE is executed.

Bounded failed-state reports now survive child/queue/status/inventory and are displayed by the left workflow; actual mechanism-report immutability is qualified. See the bounded representation below. Browser settings/state/persistence/failure/source-inspection acceptance now passes2 workflows; actual solving/publication cancellation and wall/memory/DOF refusal pass5 distinct boundaries over2 runs. A separate genuine four-state-cycle fixture now matches an independent3x3 reference and refuses at iteration7. Indexed large-state/graphical extensions remain separate from the bounded axial model. The earlier baseline increment was test-only. The subsequent diagnostics increment adds migration0026 only in disposable test databases; user DB/main runtime remain unchanged.


## Bounded failed-state representation — 2026-11-14

Mechanism, repeated active-set and iteration-exhaustion failures now carry a typed diagnostic: failed source case, zero-based iteration, completed transition count, member/active counts, up to16 inactive source member IDs and the last8 completed transition summaries. Each summary has its iteration, residual in N, trial/resulting active counts, total changed-member count and first16 changed IDs. Excerpt lengths and omitted counts are explicit. The parent validates context/source/task/case/budgets/member identities; bilateral members cannot appear as changed/inactive excerpt IDs. No failed displacement/force vector or partial successful case is exported.

The existing immutable task_diagnostic field, fenced Worker settlement, status API and backup inventory are reused. Forward migration0026 extends the existing failed-only/no-output/attempt-lineage/64KiB guards; old direct and P-Delta reports retain their versions. No new result store or queue. Kernel arithmetic, tolerance decisions, stability thresholds and original DOFs are unchanged. Only the three specified numerical failures receive this trace; cancellation/resource/unsupported-input errors retain their separate refusal semantics.

The existing left axial workflow displays bounded summaries and inspection buttons for retained source IDs. It validates source/revision/case, iteration/count/transition consistency and excerpt identities before display. The original project definition, source geometry, loads, section and rendering visibility are not changed by a failed state. Actual failure-browser acceptance now verifies the bounded case/iteration trace and source inspection, with unchanged exported model/library. Schema0026 has been applied only to disposable qualification databases; persistent user DB/main installed runtime are untouched.


## Selected-scope readiness — 2026-11-14

Saved-case axial input scopes now explicitly request the existing spatial native compiler policy and every selected base/linear-add case. The callback implementation is shared with the existing P-Delta scope action. Source definitions and original model data continue to use the same project snapshots/undo/JSON path. Browser tests recover exact opposite states/displacements under base and reversed load combinations, while a failed one-way member can be inspected in its original frame without a successful result.

The genuine cycle witness has three explicitly modeled bilateral supports and eleven one-way axial directions; no regularization is added by the solver. Independent3x3 tangent solutions give a four-state cycle from iteration3 to7; native counts/changed members/residuals match before refusal. The test fixture is fixed and labeled synthetic. This supplements the earlier tolerance-band repeated-set test.

See [readiness evidence](../examples/native-completion/R17/ready-review-2026-11-14/evidence.json). Browser2 passed168.07s;4 cancellation/resource checks passed in a5-case178.05s run with one initial stale-code assertion failure; focused DOF-admission1 passed34.73s; genuine-cycle1 passed3.57s; frontend12 and local build passed. Successful disposable DBs were stopped and data removed; the failed run remains retained. Current wheel source/migrations were byte-audited, with no installed-worker/restore claim. Backend source matches prior diagnostics qualification. User DB/main runtime unchanged. READY_FOR_REVIEW applies to the declared axial scope and requires user review; wider formulations/platforms/deployment/global uniqueness are separate.
