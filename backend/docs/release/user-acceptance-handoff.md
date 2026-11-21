# Windows/local user acceptance handoff

2026-11-16. **Package review passed; own-model acceptance NOT_RUN_PENDING_MODEL.**
The user confirmed that no model is available now. No user acceptance is granted.
Clean-OS qualification is separately BLOCKED_NOT_RUN because no separate target
is available; it is excluded from passing evidence. Full G1 remains closed.

## Reviewed delivery and evidence

The [review result](../../examples/native-completion/R30/user-acceptance-review-2026-11-16/review.json)
rechecks all three selected declarations, artifact SHA256/size, wheel/ZIP CRC and
safe paths, fresh-install evidence and sealed receipt hashes. The wheel, local
frontend ZIP and pinned requirements match the
[review delivery](../../examples/native-completion/R30/spectrum-release-2026-11-16/delivery/delivery.json).
The archive scan found no private configuration/test directories. Earlier receipts,
declared scopes and binary files remain unchanged. No numerical/browser suite was
repeated for this review.

Current evidence includes native2814 and frontend225 checks,102 distinct scoped
PG cases/30 profiles including15 browser workflows, plus the separate fresh public
registry installation/services smoke. That smoke audited34 distributions/386 app
sources/416 packaged resources/4,981 RECORD hashes and passed one real services/
restart case82.49s on this Windows host. These are qualification fixtures, not a
substitute for acceptance of the user's engineering model.

## Selected scope and known limits

| Scope | Reviewed behavior | Limits that matter for acceptance |
| --- | --- | --- |
| Saved modal / linear modal history | Frozen modal inputs; typed modal/history queries, exact indexed peaks and stored-block playback | Explicit linear model, mass/damping/record/initial state; no missing-mass correction, multisupport or adaptive timestep; timestep suitability needs an engineering reference |
| Response spectrum | Frozen modal dependency, native SRSS/CQC, protected scalar peaks/JSON/CSV, undeformed nodal-sample map | Unsigned nonsimultaneous peaks; no simultaneous vector or subtraction of nodal peaks for story drift; no100/30/code spectra/design envelopes/wall-pier spectrum resultants/filled contours |
| Selected nonlinear subsets | EB initial-force P-Delta; canonical unilateral axial; bilinear series hinges; original Q4 metal-J2 static layers; pure-hinge direct history | No general material/geometric coupling, large rotations, dynamic J2 or RC; no unimplemented asynchronous nonlinear report claim |

All scopes are bounded Windows/local synthetic qualification. API maxima are not
validated engineering capacity or an SLA. Dense float64 tables can be cramped in
narrow panels; assess readability with the actual user's output when available.
Linux/cloud, clean-OS provisioning, deployment and real-data cutover remain outside
this handoff. The application package and migration head remain0.1.0 and
`0027_material_static_diagnostics`; this review performs no persistent upgrade.

## Acceptance worksheet — complete when a model is available

| Input | Current value |
| --- | --- |
| Owner / reviewer | Pending |
| Workspace model path, file format and revision/checksum | Pending model |
| Selected analysis and engineering purpose | Pending |
| Units, geometry, boundary conditions, material/section sources | Pending |
| Loads/mass, damping/records/spectrum, initial state/timestep as applicable | Pending |
| Independent expected quantities, units and reference/source | Pending |
| Agreed comparison tolerances and resource/size suitability | Pending; do not invent values |

Use the existing model as supplied and retain its original bytes. Confirm that its
required physics lies inside a reviewed scope before execution. Unsupported inputs
must be refused or explicitly scoped; do not add guessed supports, stiffness,
mass, engineering parameters or success criteria. Expected values need a stated
independent analytical/benchmark reference; do not execute retained vendor solvers.

Once inputs and criteria are agreed, perform this focused workflow in an isolated
test installation:

1. Import/open, inspect units and inputs, save and reload the representative model.
2. Review the frozen model/plan and required modal dependencies; submit the job.
3. Verify terminal state, actual result source/version, numerical reference and
   relevant tables/plots/probes using the agreed tolerances.
4. Check the supported download/export and checksum where that analysis provides
   one. History/nonlinear typed queries do not imply a static/CSV report route.
5. Make one relevant input edit and verify stale results are invalidated; record
   any usability or correctness issue and fix/recheck only the affected flow.
6. Save commands, file/source/result hashes and comparisons. Obtain the user's
   review of the concrete result before recording acceptance.

| Outcome | Status |
| --- | --- |
| Delivery/evidence review | PASSED |
| Own-model execution and numerical comparison | NOT_RUN_PENDING_MODEL |
| User acceptance | PENDING; not granted |
| Clean OS/VM | BLOCKED_NOT_RUN; no separate target |
| Deployment / real-user cutover | NOT_RUN |

No further action is required from the user until a model is ready. At that point,
provide the workspace path, desired analysis and expected/reference results.
