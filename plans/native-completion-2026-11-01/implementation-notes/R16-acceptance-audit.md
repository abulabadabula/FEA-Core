# R16 requirement and evidence audit

2026-11-14. Status: **READY_FOR_REVIEW** for the selected scope. Selected environment: Windows, local PostgreSQL, native EB initial-force formulation. This is an audit of the [actual R16 prompt](../prompts/R16-pdelta-production-ui.md), not a new feature list. Historical notes remain unchanged.

| Required behavior | Implementation / evidence | Assessment |
|---|---|---|
| Distinct production analysis type | `p_delta` task, review, queue, worker, fenced publisher, API/SDK and independent controls; installed CLI and real browser runs | Qualified in selected profile |
| Freeze steps, iteration limits and dual tolerances | `FrozenPDeltaTask`; exact request/review binding, project settings and revision metadata | Qualified |
| Solve cases/combinations independently | Per-case zero state in native kernel; numerical order/leakage and nonlinear combination counterexample; real multi-case API/browser | Qualified |
| Preserve Ke+Kg, released-load condensation and original mapping | Native double-hinge closed-form test, distributed-load/end-release linear limit, rigid-floor/end-region linear limit; real generated-node/member result readback | Qualified for tested profiles |
| Quality gate and EB-only capability | Reassembled final-state checker and immutable receipt; independent analytical references test it. Shared assembly/recovery helpers are disclosed; this is not an independent FE oracle | Qualified with stated basis |
| Unsupported objects retained and locatable | Service returns `PDELTA_ELEMENT_UNSUPPORTED` with pointer/ID; UI has **Inspect unsupported element**. No element-dropping path | Qualified: real Timoshenko refusal/location browser1, unchanged model/library, disabled submit, zero jobs/artifacts |
| Explicit EB second-order selection, parameters and combinations | Existing left workflow has separate scope/review/submit controls; saved case checklist and convergence settings; undo/JSON/reload | Qualified by real browser |
| Iteration/nonconvergence diagnostics | Success iteration pages and immutable failed-step nonconvergence report, with case/step/scalars and UI table | Qualified |
| Instability diagnostics | Bounded source/task-bound failed case/step/iteration/load factor/phase and completed scalar history through real native child/queue/status/UI; failed-matrix metrics unavailable, no trial vectors | Qualified: native66, PG/Worker2 and real failure browser1 in separate runs |
| Instability cannot publish success | Independent unbraced weak-axis refusal; new real API/Worker test in `test_r16_refusals.py` | Qualified: actual production refusal checks passed |
| Exceeded limits/cancellation cannot publish success | Real child wall/DOF/OOM checks, metadata iteration budget, active solving and staged-publication cancellation, lease/reaper, revocation/fencing | Qualified at recorded boundaries |
| Tampering cannot publish success | Existing request/receipt/artifact bindings; new actual admission/publisher/staged-byte mutation checks in `test_r16_refusals.py` | Qualified: actual production refusal checks passed |
| Analytical, refinement, sign and small-system checks | Independent braced tanh/linear/tan matrix, axial chains, explicit geometric-stiffness matrix/double-hinge condensation, native linear-limit and combination regressions | Qualified for recorded cases; affected regressions rerun on current source |
| Real API/Worker/query/browser and installed path | Browser workflow, native OS process, indexed queries, isolated wheel/CLI, backup/restore and fresh-authority exact reanalysis | Qualified in selected Windows/local profile |

Historical pre-diagnostic-source evidence: the regression run contains 53 passed cases, 37 deselected cases; the separate actual PG/Worker refusal run contains 6 passed cases (173.11s). See [refusal evidence](../../../backend/examples/native-completion/R16/refusal-audit-2026-11-14-a/acceptance.json). Together these are 59 passed checks across two runs; it is **not** a claim that the entire repository passed. Source/lock comparisons against the recorded browser, limits, revocation, install/restore and numerical profiles are saved in [evidence-bindings.json](../../../backend/examples/native-completion/R16/closing-audit-2026-11-14/evidence-bindings.json). Each profile remains a separate run.

## Scope correction

Continuous section-force distributions, curved shape interpolation, maximum-capacity testing and every platform were repeatedly listed as blockers in earlier incremental notes. They are useful extensions/qualification goals, but are **not explicit R16 exit requirements**. The prompt explicitly excludes shell geometric stiffness, Timoshenko second order, plastic/geometric coupling and large rotations. The common rules allow a declared Windows subprofile while cross-platform work remains under R22/R23/R30.

Current generalized end-action tables/ordinates and frozen nodal-chord deformation remain accurately labelled. No missing curves are fabricated. Existing native-only/vendor exclusion policy remains unchanged.

## Selected-scope exit review

The two required gaps are closed: current-source instability case/step/iteration/phase/history now passes the real child/queue/API/UI path, and dedicated unsupported-object browser acceptance opens the retained Timoshenko frame without job admission or model mutation. A new noneditable installed wheel processes success, nonconvergence and instability; backup/restore exactly reproduces all3 statuses and4 successful signed query types, then fresh-authority reanalysis reproduces the same receipt/queries.

New separate runs: unsupported-browser1 passed68.23s; installed CLI/backup-restore1 passed207.88s. Current source/lock matches the native66/frontend18/PG2/failure-browser1 evidence from the preceding increment. Historical resource/cancellation/revocation/tamper/ordinary-browser profiles remain separate and are not claimed as rerun. The only backend source differences from that earlier lifecycle evidence are pdelta_diagnostics.py, pdelta.py and advanced_child.py; current-source checks cover those affected paths. The final-state quality checker still shares native assembly/recovery helpers; independent analytical expected values remain the numerical reference.

READY_FOR_REVIEW applies only to the bounded Windows/local EB profile. User acceptance, all-platform/full-repository/max-capacity qualification, optional continuous curves and excluded formulations are not claimed. See [readiness evidence](../../../backend/examples/native-completion/R16/ready-review-2026-11-14/evidence.json), [unsupported browser](../../../backend/examples/native-completion/R16/unsupported-browser-2026-11-14-b/acceptance.json) and [installed/restore](../../../backend/examples/native-completion/R16/installed-instability-2026-11-14-a/acceptance.json). The initial unsupported-browser harness assertion failure is retained; only the assertion changed from absent Submit to disabled Submit.

472 types/head0025; no migration or product changes in this final review. The refreshed wheel is confined to the isolated test environment. Persistent user DB and main installed runtime remain unchanged. Next sequential work: R17 acceptance/gap review.
