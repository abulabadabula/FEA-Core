# S1 Windows/local native static review profile

2026-11-16 status note: this is the preserved 2026-11-06 review profile. Its source/wheel/schema receipts are historical after later domain changes. It does not qualify the current checkout or S2/S3; see the [current gap audit](../../../plans/native-completion-2026-11-01/implementation-notes/R30-S2-S3-gap-audit.md).

The selected Windows/local static milestone is **READY_FOR_REVIEW**; overall R30 remains **PARTIAL**. [R30 evidence](../../examples/native-completion/R30/milestone.json) binds 2225 complete ordinary native tests,128 frontend tests/build and238 real PG executions across17 separately passing profiles, including21 declared browser workflows. This profile grants no production deployment, real-data cutover, engineering-scale accuracy/throughput SLA, Linux or complete G1 approval. User/project review remains necessary before ACCEPTED.

The machine declaration is [profile.json](../../examples/native-completion/R30/profile.json). It selects five engines: `native-2d`, `native-3d`, `native-plane-2d`, `native-shell-3d`, `native-connected-3d`; analysis is `linear_static`. Existing API/registry rules still validate the entire frozen model. A profile name never turns on a disabled combination or bypasses a quality/authorization/resource gate.

| Selected capability | Concrete boundary and current acceptance path |
| --- | --- |
| Frames | 2D/3D EB and explicit 3D Timoshenko; sourced J/Ay/Az, units, axes, releases, prescribed displacement, selfweight, stiffness bases/fully rigid ends; native mathematical tests and actual section/frame UI save/review/jobs/results |
| Planes/surfaces | Matching Cartesian plane stress/strain, membrane, Adini thin plate/thin shell, MITC4 thick shell and selected frame/shell mixes; independent patch/strip expectations, actual model edit/save/review/child/sampling/reconnect/frozen revision |
| Connections/buildings | Supported explicit spatial Equal/XY diaphragm/rigid Body; selected offset/rigid-end/story/pier definitions, physical support and constraint actions; real connected UI and SDK/API probes |
| Mesh | Existing bounded Cartesian plate/wall/boundary-member and explicit rectangular-opening UI subset; preview, history, approval, frozen source/FE mapping, actual native job and original-entity probes |
| Results/export | Original SI float64, indexed NPY pack/chunks, bounded binary/JSON queries, frozen sample viewer/exact probe, CSV/JSON queued exports, cancellation and refreshed authorization |
| Lifecycle/runtime | Restricted PostgreSQL roles and shared durable queue; Windows isolated trees, actual installed services/restart/reaping/fencing, scoped conservative GC, isolated v1/v2 backup restore and legacy forward migration |

Material behavior is supplied linear elastic/isotropic. No section, shear correction, support, load or design property is inferred from this profile. Display scaling changes geometry presentation only. Raw integration-point samples have their original axes/location; component extrema are not simultaneous signed vectors. No design-code compliance conclusion is generated.

Existing default admission settings are 50,000 DOF,120 s and2048 MiB; individual plan/adapter limits may be lower. Query rows are capped at1000, binary pages at524288 bytes, static exports at100000 rows/16 MiB, and local backup at10000 objects/16 GiB combined. These are policy ceilings, not validated model scale. Current qualification is small synthetic cases; use the exact observed models/tolerances in the individual receipts. Worker/BLAS defaults remain one; operators must budget all workers, pools, tenants and memory explicitly.

## Evidence gates

| Original gate | Selected Windows/local requirement | Overall scope that remains open |
| --- | --- | --- |
| G1-N | Complete current native ordinary collection/execution, independent numerical tests and exact selected API/SDK/UI probes | Unselected analyses/materials/geometries and engineering-scale models |
| G1-D | Source/revision/ETag/CAS, job/lease/reaper/fencing, idempotency/accounting and atomic publication checks | Future domains require their own dependency and durability acceptance |
| G1-S | Two tenants/four projects, API/RLS/event/indexed query/chunk/export/artifact/cache revocation and failure checks | Target provider/cloud identity/storage not supplied |
| G1-L | Installed noneditable wheel/migrations, disconnected local browser, Windows tree limits and real service restart | Actual Linux/clean Windows-Linux VM/remote CI: PARTIAL |
| G1-U | Actual built section/frame/surface/connection/mesh/viewer/export/runtime/restore workflows, SDK equality and shared GUI/old-JSON checks | Future UI and unselected product domains |
| G1-R | Real coordinated backup/isolated restore/GC, old-authority rejection and config/log redaction | Original nonproduction target deployment/cloud/real-data migration: PARTIAL |
| Selected G2 | Static surface patch/mesh/mapping/constraint and explicit model-proposal tests within the selected domain | Full G2 AI/large-model/other shell combinations are not selected |
| G3 | NOT_SELECTED | Production dynamics, second order, nonlinear history and optimization require their own stages |

The older matrix's additional G1-B lifecycle row maps into original G1-R here. Telemetry/security remains checked in G1-S/R. A local milestone can be ready for review while original G1-L/R remain PARTIAL; `full_g1_release_allowed` always stays false. Historical failed runs and vendor exclusions retain their original status.

Current telemetry has a narrower engine-label allowlist than the selected solver set: native-2d/native-plane-2d have dedicated labels, while native-3d/native-shell-3d/native-connected-3d use the generic metrics bucket and omit that context field. Job/attempt/result traces still identify their frozen plan/manifest and actual engine. This milestone does not certify per-engine aggregate metrics for those three engines. The old vendor label remains metadata compatibility only; no vendor engine is registered or executed. Extend label coverage and its own regression evidence in a subsequent observability increment.

From the reviewed checkout, run the operator-only checker after the declared profiles finish:

```powershell
cd backend
.venv/Scripts/python.exe -m scripts.check_milestone --evidence examples/native-completion/R30 --output examples/native-completion/R30/milestone.json
# Expected exit 2 until the original full G1 requirements have actual evidence:
.venv/Scripts/python.exe -m scripts.check_milestone --evidence examples/native-completion/R30 --output examples/native-completion/R30/full-g1-blocked.json --require-g1
```

The checker binds current source/frontend/contracts/build/locks/migrations, the complete independently collected ordinary selection, native/JUnit/runner agreement, every declared PG run independently, actual installed bytes and all declared browser receipts. Empty, failed, skipped, partial or mismatched reports fail. It never merges a failed profile into a green JUnit, treats an excluded test as passed, signs an archive or certifies a production deployment.

## Delivery and operator sequence

[Delivery manifest](../../examples/native-completion/R30/delivery.json) names the unchanged verified R24 wheel and a separate ZIP of exactly nine static build files. ZIP extraction is checked against original file hashes. Environments, databases, operator configuration and bearer files are excluded. Keep the reviewed checkout/evidence with the delivery manifest; dependencies/PostgreSQL/service management are prerequisites, and this package is not a clean-machine installer.

The exported hash-pinned base+SDK requirements retain platform markers; their33 active Windows dependency versions exactly match the34-distribution installation including the application. Six actual native beam benchmark samples at concurrency2 observed6/12 DOF and20/40 nonzeros, p95 **2473.281 ms**, maximum peak **134066176 bytes**, and maximum independent displacement error **8.674e-19 m**. These small measurements include child startup and file/provenance validation; queue latency/SLA remain unmeasured. Source/lock/script hashes and individual observations are in the benchmark receipt.

1. Verify delivery/source/dependency/migration hashes. Use Python3.12/PostgreSQL17 and the locked base+SDK dependency set; install the wheel noneditable. No vendor extra is selected. Numerical children do not receive DB credentials.
2. For a new installation, use a new empty loopback database and new private directory. Supply the operator URL only through `FEA_INIT_DATABASE_URL`; initialize with explicit solver flags for the selected engines. Follow the [runtime guide](../runtime.md). Never put DB URLs/worker/operator secrets into frontend assets or browser configuration.
3. Start matching API/Worker/scheduler processes with private configuration and new stop markers. Use `doctor --check-services` and typed readiness. A stale/missing service is not ready. Configure static-host routing/CORS/hosts separately; no target TLS/proxy/cloud deployment is certified here.
4. For an existing installation, drain old writers, take/review a coordinated backup, rehearse restore/forward migration in a new isolated target, review current explicit restricted-role grants, and compare source/plan/result/index/exports. Follow the [lifecycle guide](../lifecycle.md); initialization does not overwrite or upgrade an existing installation.
5. Retain failed evidence, review target settings and route traffic only under separate applicable authorization. Restore rotates credentials; reconnect and restore original server jobs. A tombstone or revoked authority clears transient result values/probes and reports the actual API error/trace. Numeric RPO/RTO and off-site/rotation policy remain operator inputs.

No S2/S3/S4 or X topic begins as a side effect of producing this review profile. Continue the default plan with actual Linux prerequisites when available, or an explicitly scoped independent Windows stage; all unverified environments and future domains remain visible in EXECUTION_STATUS.
