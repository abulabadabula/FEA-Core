R13 Windows/local bounded scope READY_FOR_REVIEW (2026-11-08). S16 completes the admission-bound refinement and qualification:963 affected native tests, strict typing303/Ruff, fresh source303 installed audit/unchanged34 package versions, installed32-station success/64-station safe residual refusal and current480-coordinate cancellation pass. Prior S15 verifies sparse bending16/32 and axial480 success; S12 verifies coupled/repeated groups; S13 verifies the existing UI. These are separately retained incremental profiles, not one combined release run.64-station residual acceptance, general dependent mass/dense-fill scale and other platforms remain unqualified. Next planned step R14. [Evidence/scope](plans/native-completion-2026-11-01/implementation-notes/R13.md).

R13-S15 update (2026-11-08): sparse inertia now verifies the16/32-station massless bending-rotation fixtures. Exact sparse diagonal-congruence/shift residuals and bounded exact columnwise factor-inverse norms tighten uncertainty without widening brackets, tolerances or resource limits; no dense inverse/eigensolver fallback. Final963 affected native tests, typing302/Ruff, fresh source302 installed audit/unchanged34 versions and five actual installed-Worker PG cases pass, including prior480-coordinate success.64-station bending admission still refuses. UI/schemas/locks unchanged; R13 remains PARTIAL for broader admission/mass/scale/platform qualification. See [scope/evidence](plans/native-completion-2026-11-01/implementation-notes/R13.md).

R13-S14 update (2026-11-08): fixed sparse/dense accumulation disagreement in the independent reported-residual check without changing any tolerance or spectral reference. Physical planar cantilevers now qualify free massless bending rotations:4/8 stations with sparse inertia,16/32 with explicitly selected dense spectral verification. Sparse-reference16/32 and admission64 refusals remain unchanged. Final946 affected native tests, typing301/Ruff, fresh source301 installed audit/unchanged34 versions and four actual installed-Worker PG cases pass. UI/schemas/locks unchanged; no new browser run. R13 remains PARTIAL for broader sparse-reference, mass/scale and platform qualification. See [scope/evidence](plans/native-completion-2026-11-01/implementation-notes/R13.md).

R13-S13 update (2026-11-08): versioned sparse solver/admission/range diagnostics now flow through frozen plans, raw results, bound published summaries and the existing result panel. Actual inverse applications are distinguished from iterations; independent numerical quality remains separate. Final938 affected native tests, typing301/Ruff,161 frontend tests/local build and fresh source301 installed audit/unchanged34 package versions pass. Actual installed repeated240 Worker and installed Worker/SDK browser pass in two separately retained green PG profiles (2 cases, then1 browser rerun after display spacing); no tolerances, algorithms, limits or dependencies changed. R13 remains PARTIAL for broader free-rotation/dependent-mass/scale/platform qualification. See [scope/evidence](plans/native-completion-2026-11-01/implementation-notes/R13.md).

R13-S12 update (2026-11-08): one bounded same-operator inverse/subspace refinement fixes a reproduced repeated-mode physical-residual failure without changing tolerances, ARPACK controls or resource caps. Independent coupled-branch/eigenspace/group-mass checks, final927 native cases (one historical comparison excluded), typing301/Ruff and three actual installed-Worker PG cases pass. Coupled160 and repeated240 reduced-DOF fixtures publish verified four-mode results; truncated repeated groups refuse publication. Fresh source301/migration13 wheel audited with unchanged34 dependencies; contracts/frontend/locks unchanged. R13 remains PARTIAL for public solver diagnostics and broader physical/scale/platform qualification. See [scope/evidence](plans/native-completion-2026-11-01/implementation-notes/R13.md).

R13-S11 update (2026-11-07): independent sparse verification now computes the stored-factor reconstruction residual with exact sparse rational arithmetic and an upward float bound. Scientific brackets/tolerances and public limits remain unchanged; uncertain shifts still refuse. Final919 native3d/contracts (one historical comparison excluded),59 focused/Ruff/strict typing301 and three actual installed-Worker PG checks pass. The specified480-coordinate chain now publishes fully verified results under the60s budget, with real cancellation/deadline protection. A fresh source301/migration13 noneditable wheel is audited with unchanged34 versions; contracts/frontend/locks unchanged. R13 stays PARTIAL for broader models, mass ranges, platforms and whole-reference formal qualification. See [scope/evidence](plans/native-completion-2026-11-01/implementation-notes/R13.md).

R13-S10 update (2026-11-07): fixed-total-mass chain scale/resource harness and read-only installed-reference diagnosis added. Final52 focused native checks/Ruff and five actual installed-Worker PG checks in one green profile pass. Full sparse solver+verification succeeds for64/240-coordinate chains;480 is refused for inertia uncertainty, not qualified. Actual wall/deadline/no-publication and cancellation paths are recorded; two earlier4-pass/1-fail profiles and their stopped failed databases remain retained. Production source301, public contracts, frontend, locks and limits are unchanged; the S9 audited installed wheel/34 dependency versions are reused after exact byte verification. R13 remains PARTIAL; next independently justify tighter reconstruction-error accounting and requalify480 without widening tolerances. See [scope/evidence](plans/native-completion-2026-11-01/implementation-notes/R13.md).

R13-S9 update (2026-11-07): explicit experimental `sparse_inertia/1` verification is integrated into the complete modal quality gate, frozen plan/result metadata and shared UI. Default verification remains dense; selection never falls back. Final native3d/contracts907, frontend161/local build, strict typing301/Ruff and four real PG cases in one green profile pass, including installed Worker success/postprocessing cancellation/output refusal and actual installed Worker/SDK browser history/reference checks. Source301/migration13/noneditable audit and unchanged34 dependency versions pass. R13 remains PARTIAL: no larger limits, formal interval certification, general dependent mass, engineering-scale or Linux/cloud qualification. See [scope/evidence](plans/native-completion-2026-11-01/implementation-notes/R13.md).

# Test-PDF / PDF2STRUCTURE

S1 Windows/local native static is ready for review within the [R30 qualification profile](backend/docs/release/S1-Windows-local.md). The [current evidence](backend/examples/native-completion/R30/acceptance.json) and [verified delivery manifest](backend/examples/native-completion/R30/delivery.json) bind the installed backend, static frontend, tests and checksums. Full G1/Linux/cloud/engineering-scale remain unverified; no production deployment or real-data cutover is implied.


PDF-based structural modeling and independent 2D/3D FEA preprocessing workspaces.

## Repository layout

```text
frontend/  React + TypeScript + Vite application
backend/   Python API, identity/RLS, revisions/plans and native 2D raw statics
docs/      Shared GUI and architecture documentation
```

The repository retains the history of `abulabadabula/Test-PDF`. The former root-level frontend now lives in `frontend/`. See [frontend/README.md](frontend/README.md) for modeling details and [the bilingual GUI plan](docs/GUI_PLAN.zh-CN.en.md).

## Local frontend development

For the existing Windows manual-test installation, use root `Start-Local.ps1` / `Stop-Local.ps1` to manage the full local stack without reinitializing data. See [one-command local startup](docs/LOCAL_START.zh-CN.md). `Start-Local.ps1 -Check` is read-only; `-OpenBrowser -CopyToken` opens the login page and copies the private local token only when explicitly requested.

Use Node.js 22.13 or newer and npm. In PowerShell, from the repository root:

```powershell
npm ci --prefix frontend
Copy-Item frontend/.env.example frontend/.env.local
# Default local profile needs an operator-issued backend token; no Supabase settings.
npm run dev --prefix frontend
```

If `frontend/.env.local` already exists, keep it instead of overwriting it. Real local environment files are ignored by Git. `VITE_` values are exposed to the browser; never put server secrets or Supabase service-role keys in them.

```powershell
npm run build --prefix frontend
npm run preview --prefix frontend
$testFiles = @(Get-ChildItem frontend/tests/*.test.mjs | ForEach-Object { $_.FullName })
node --experimental-strip-types --test @testFiles
```

The Vite development server proxies `/api` to `http://localhost:8000`. This development proxy does not deploy a backend or configure production API routing. See [backend setup and implementation status](backend/README.md) for project/revision/plan APIs, verified native 2D/optional Pynite 3D statics, durable PostgreSQL scheduling, independent Windows solver workers, shared quality checks and authorized job/SSE/result/Range download APIs. [M16 clients and profiles](backend/docs/clients.md) documents the Python SDK and **Tools → Save & Analyze** in both FEA workspaces, including refresh recovery and frozen-revision results. Local mode needs no Supabase; existing cloud identity/project entry points remain configurable. Linux isolation, large asynchronous exports and real target S3/cloud acceptance remain outstanding.

[M17 local runtime instructions](backend/docs/runtime.md) cover `fea init/serve/worker/scheduler/doctor`, restricted database roles, private local credentials, actual readiness checks and orderly restart. Install PostgreSQL separately and provide a new empty loopback database for initialization. Deployment templates are supplied with explicit unverified limits; no cloud deployment is implied.

[M18 observability and release checks](backend/docs/release/README.md) document safe structured events, request/job/attempt/result correlation, bounded local metrics and repeatable numerical measurements. Release evidence checks reject failed, skipped or missing required cases.

[M36 lifecycle and recovery](backend/docs/lifecycle.md) provides scoped result deletion, conservative GC with dry-run/audit, coordinated private DB/file backup and restore into a new isolated installation. Local recovery preserves historical results/accounting and rotates target credentials. [Verification evidence](backend/examples/recovery/README.md) records the Windows scope; full G1 remains blocked by deployment, Linux/cloud recovery and the remaining retention/migration requirements.

[M19 typed commands and proposals](backend/docs/proposals.md) provide reviewable model edits, atomic ETag/CAS application, idempotent receipts, version-based undo/redo and explicit 2D/3D parameter frames. Full source libraries remain preserved; modeling publication does not authorize analysis or invoke an LLM. [Local evidence](backend/examples/proposals/README.md) records the verified scope.

[M20 offline plane continuum](backend/docs/plane-continuum.md) adds CST/Q4 plane stress
and plane strain through `fea plane-solve`, including consistent body/edge loads and
raw integration-point stress. This independently tested substage remains separate from
the opt-in production execution described below. See the
[examples](backend/examples/plane/README.md). Pynite remains the temporary 3D engine.

M20 now freezes explicit edge traction in canonical model revisions and compiled loads;
[formal examples and evidence](backend/examples/plane-freezing/README.md) cover immutable
old/new versions and protected geometry edits. [Test-data retention](backend/docs/test-data-retention.md)
removes only each new successful, stopped test database's data while retaining logs/receipts;
historical clusters are preserved.

[M20 portable plane checks](backend/docs/plane-quality.md) add versioned CSR/node results
and an independent offline `plane-check` command. It verifies the frozen physical model
against K/load/reaction/strain/stress data and rejects coherent numerical forgery. The
verified scope is pure CST/Q4 consistency; the command itself remains offline.

[M20 pure-plane production](backend/docs/plane-production.md) adds the explicitly enabled
`native-plane-2d` adapter, frozen plan/attempt binding, shared integration-point results,
independent quality checks, Windows Worker publication and authorized point queries.
The subsequent mixed and derived production stages are linked below.
See [production evidence](backend/examples/plane-production/README.md).

[M20 mixed offline recovery/checks](backend/docs/plane-mixed-quality.md) now include
frame/truss end releases and samples plus independently assembled member/plane quality.
See the [offline evidence](backend/examples/plane-mixed/README.md).
The subsequent [mixed production path](backend/docs/plane-mixed-production.md) adds
shared member/point rows, real rotation masks and isolated Worker publication;
[stage evidence](backend/examples/plane-mixed-production/README.md) is recorded separately.
[M20 derived results](backend/docs/plane-derived-results.md) add signed/nested
combinations, point-aware envelopes and bounded authenticated queries/SDK pagination.
See [current acceptance](backend/implementation-notes/M20-derived.md).

[M21 explicit validation](backend/docs/explicit-mesh.md) and
[structured rectangle generation](backend/docs/generated-mesh.md) provide CST/Q4
quality/topology checks, source/FE/render and generated-node provenance maps, and
private revision-bound inputs through HTTP/SDK and offline CLI.
[Frozen mesh plans](backend/docs/frozen-mesh-plans.md) now execute selected inputs
on their original revision with FE source-result/envelope identity. The opt-in
[boundary profile](backend/docs/boundary-mesh.md) now shares plane/member FE nodes
and preserves releases, intensity and original-member station/side results; see
[current M21 progress](backend/implementation-notes/M21.md).
The bounded 2D M21 scope is READY_FOR_REVIEW after unified acceptance;
[the matrix and evidence](backend/docs/mesh-acceptance.md) cover all three profiles,
frozen Worker execution and source publication safeguards.

[M22 Equal MPC](backend/docs/equal-production.md) now supports explicit 2D
frame/truss production plans, isolated Workers, independent checks and atomic
publication, alongside the [offline interface](backend/docs/equal-mpc.md).
Physical support reactions and constraint actions use separate queryable fields.
[Production examples](backend/examples/equal-production/README.md) are repeatable;
[Offline eccentric XY diaphragm](backend/docs/diaphragm-xy.md) is also available
with independent checks and nonzero prescribed displacements. Its separate opt-in
[production engine](backend/docs/diaphragm-production.md) now supports frozen plans,
isolated Windows Workers and atomic publication. [Offline Body](backend/docs/body-rigid.md)
provides full 2D/3D rigid compilation and 2D solving. Its opt-in
[2D production engine](backend/docs/body-production.md) now uses frozen plans,
isolated Workers and atomic publication; spatial Body solve remains closed.
3D continues to use PyniteFEA 3.2.0.

## Vercel frontend deployment

Keep the existing Vercel project and GitHub repository connection. When publishing this directory migration, update that project's build settings:

| Setting | Value |
| --- | --- |
| Root Directory | `frontend` |
| Framework Preset | Vite |
| Build Command | `npm run build` |
| Output Directory | `dist` (relative to `frontend/`) |
| Install Command | `npm ci` or automatic detection |

Preserve the project's existing domain and environment variables. Set `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` for the appropriate deployment environments. Verify direct navigation to application routes such as `/editor/...`; any SPA rewrites must still target the frontend's `index.html`.

Changing the Root Directory affects future builds: coordinate the setting with the commit that moves the frontend. A successful existing deployment is not replaced until a new deployment is published. Backend code will need a separate deployment configuration based on its runtime; adding a `backend/` folder alone does not deploy it.

## Version control

Do not commit dependencies, build output, local environment files, credentials, backup ZIPs or generated patches. Commit source, tests, dependency lockfiles and sanitized configuration examples. Keep frontend/backend interface changes together when applicable.

M22 adds [source connection inspection](backend/docs/connections.md) via a read-only revision API, SDK and CLI. Shared DOFs, independent rotations, local releases and coincident node IDs remain explicit. [Current acceptance evidence](backend/examples/connections/acceptance.json) records 1475 ordinary + 196 selected real PostgreSQL tests, with PostgreSQL coverage split across 151 logged passes before a runner timeout and 45 successful remainder cases, seven installed hand-reference solves and five rejection boundaries. M22 remains PARTIAL; 3D still uses pinned Pynite and own M24 stays deferred.
