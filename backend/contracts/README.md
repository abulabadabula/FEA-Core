# Public contracts

M23 adds the opt-in Cartesian rectangular MITC4 shell compiler policy, compiled
`shell4`/surface-traction support, `NormalPressureLoad`, and four portable shell
point/case/member/raw DTOs. Native shell raw is `fea-shell-execution/1.0`.
Existing `ResultField` now has explicit shell resultants/surface stresses,
`surface_side`, axes, Gauss identity, exact formulation and physical units;
`ResultControl` retains the controlling top/bottom face. Plane and shell metadata
are validated separately. Default compiler extensions and absent raw/face values
serialize away for old payloads. There are 204 domain schemas and 45 HTTP paths.
Backend schema/OpenAPI are regenerated; frontend sources/types are untouched in
this backend-only scope. See [native shell semantics](../docs/native-shell-3d.md).

M21 adds explicit planar mesh settings/request/quality/maps and private published
mesh descriptors. The subsequent structured rectangle generation extension adds
MeshGenerationSettings, MeshGeneration, MeshGeneratedEntity and MeshNodeInterpolation.
The subsequent frozen-plan stage adds MeshSelection, FrozenMeshBinding and
MeshElementBinding: **156 domain schemas / 44 HTTP paths / 191 TypeScript types**.
Optional generation fields are omitted from old explicit JSON to preserve content hashes.
Revision-scoped `mesh-capabilities`, `mesh-validation` and `meshes` preserve
authentication and private artifact access. A completed failed validation returns
a typed 200 quality report; publishing it fails with 422 MESH_INVALID. These
contracts expose bounded `structured-rectangle/1` generation and original-revision
mesh-artifact plans. Optional mesh_cell_id retains FE identity in source-area fields,
controls and envelopes; empty extensions preserve older plan/result JSON. See
[explicit mesh semantics](../docs/explicit-mesh.md) and
[generation semantics](../docs/generated-mesh.md) and
[frozen-plan semantics](../docs/frozen-mesh-plans.md).

The preceding M20 derived stage added EnvelopeQuery/EnvelopeSlice and the authenticated bounded
`envelope-queries` route: **136 domain schemas / 41 HTTP paths / 171 TypeScript
types at that stage**. EnvelopeComponent optionally retains integration-point identity/coordinates;
empty fields remain omitted in older frame JSON. Derived plane tensors explicitly
identify linear combination at the original unsmoothed points. The full frozen
policy and implementation pins bind combinations/envelopes; historical result JSON
is preserved. See [derived semantics](../docs/plane-derived-results.md) and
[current acceptance](../implementation-notes/M20-derived.md).


M20 mixed production adds optional `CapabilityRule.requires_any_elements` (omitted
when empty), a whole mixed rule in the opt-in plane engine, and mixed extrema/stress
scope literals in the existing ResultSummary. Station and integration-point controls
are retained together, with actual DOF availability. At that substage counts were **134 domain
schemas / 40 paths / 169 TypeScript types**; the derived stage above adds the
previously pending combinations/envelopes. Current descriptors and postprocessor
pins change; historical JSON remains readable and is not rewritten. See
[mixed production contracts](../docs/plane-mixed-production.md).

M20 mixed offline recovery adds optional `PlaneSolveResult.members` using existing
NativeMemberResult, strict request `member_stations` and explicit checker `allow_mixed`.
The public count remains **134 domain schemas / 40 paths / 169 TypeScript types**.
Default 11 stations and empty members are omitted from serialized legacy-shaped data.
Mixed checking requires complete member data; old missing-member results remain readable
and need an explicit re-solve for this new check. See [mixed contract semantics](../docs/plane-mixed-quality.md).

M20 pure-plane production adds `PlaneExecutionRaw`, explicit integration-point
`plane_stress`/`plane_strain` fields and controlling point locations: **134 domain
schemas, 40 HTTP paths, 169 generated TypeScript types**. The existing query supports
component projection/pagination while retaining point metadata. Plane production
uses `fea-plane-execution/1.0`; existing frame/Pynite raw schemas remain distinct.
Planner requirements now include extra postprocessing combinations/envelopes;
unsupported plane requests fail preflight. Shared postprocessor/capability pins change,
so old pinned executions require an available exact implementation or a reviewed new
plan. Saved revisions/results and historical evidence are not rewritten.
See [production contracts and compatibility](../docs/plane-production.md).

M20's earlier portable-quality substage added `PlaneSystemData`, `PlaneCheckSettings` and
`PlaneCheckResult`: 133 domain schemas and 168 generated TypeScript types. The optional
versioned CSR/node payload preserves old-result readability. Shared quality policy/report
types are reused. OpenAPI remains byte-identical with 40 HTTP paths; the new command is
offline `plane-check`, with no production plane plan/attempt or publication claim.
See [portable quality semantics](../docs/plane-quality.md).

M20's earlier frozen-load substage added `EdgeTractionLoad` in canonical `loads` and an explicit
edge index only for that compiled-load kind (then 130 domain schemas, 40 actual HTTP paths,
165 generated TypeScript types). Value is signed global XY surface traction in Pa,
with Z=0 and the original zero-based connectivity edge. Old payloads and compiled
hashes remain compatible. This is revision/compilation support; production plane plans
and result publication remain disabled. See [load semantics](../docs/plane-continuum.md).

The first M20 substage exported five real **offline** contracts: EdgeTraction, PlaneSolveRequest,
PlaneSolveResult, PlaneElementResult and PlaneIntegrationPoint (then 129 domain schemas,
40 actual HTTP paths, 164 generated TypeScript types). No plane HTTP route or production
capability is implied. The complete offline request includes edge traction; the canonical
revision alone does not. See [plane continuum](../docs/plane-continuum.md).

M15 adds FrozenPlan/CreatePlanRequest/SubmitJobRequest/JobPage, result overview/query/slice/provenance,
ExportRequest and HTTP job-link/event/error models (**109 actual schemas**). OpenAPI includes 35
implemented paths with unique operations and actual SSE/binary response media types. Persisted
plan submission requires plan ID/hash and Idempotency-Key; legacy Python submission remains.
Export execution explicitly returns 501; its request schema does not imply an async capability.
See [HTTP protocol, limits and M16 handoff](../docs/api.md).

M04 adds Project, StoredModel, Branch and Draft DTO schemas (17 exported schemas total). Their persistence adapters reuse M02 revision/hash/scope contracts; no proposed HTTP operations are generated. See `docs/schema/transactions.md` for the transaction ownership and compatibility boundary.

M05 adds AuthenticatedIdentity (18 exported schemas at that phase) and optional credential/binding/expiry fields to trusted ProjectScope. Identity validation and authorization behavior are documented in [security.md](../docs/security.md).

M06 adds nine publication/readiness/page/comparison DTOs (27 exported schemas total), and optional source profile/bytes/base fields to Draft. `openapi.json` now includes actual authenticated project/model/draft/branch/publication/history routes alongside health/identity; no solver/job routes are proposed as available. Both domain schemas and OpenAPI are regenerated by the same export script. See [revision-publication.md](../docs/revision-publication.md) for strong ETags, byte preservation, logical deletion and frozen validation semantics. ReadinessReport cannot claim analysis_ready=true; legacy revisions with validation=null have no publication check evidence.

M07 adds 13 compiler/settings/validation/indexed-data schemas (40 total), compatible defaulted AnalysisModel/EntityMap fields, and actual revision validation/compilation routes. CanonicalModel fields and canonical serialization remain unchanged; M02 combination references now allow nested same-model combinations, with cycle rejection in M07. Nonzero supported displacements belong to hashed CompileSettings. ValidationReport separates compilation_ready from analysis_ready/stability_checked (both false). See [validation-compilation.md](../docs/validation-compilation.md) for the compiled hash, DOFs, kinematic/geometry scope and unsupported extensions. Schema DTOs are not engine capability declarations.

M08 adds twelve actual planning/capability/input/preview schemas (52 total) and the implemented project capabilities/revision preview routes. AnalysisPlan.execution is optional for reading legacy M02 shapes, but legacy plans cannot execute; CapabilityRule retains its old fields while requiring complete verified rule profiles for registration. Plan hashes freeze exact versions, compiled mesh/settings, options, case DAG, budgets, outputs and verification evidence. The test-only golden fixture cannot certify a production engine. Preview is explicitly not persisted. See [analysis-planning.md](../docs/analysis-planning.md).

M09 adds Truss2D/Truss2DSection and seven portable native raw data schemas (61 total). Empty Frame2D RZ release extensions serialize away, preserving old canonical bytes/hash. RawResult.native_data carries original CSR K, RHS, DOF/node/member maps, original element stiffness/consistent and condensed loads, restored internal motion and samples. It is explicitly uncertified. Capabilities/PlanExecution can declare raw recovery with null shared postprocessor and native raw schema; certified plans still require M11. All effective solver defaults are materialized before plan hashing. Legacy absent stage/default/recovery fields serialize away, preserving M08's fixed fixture/hash. See [native-2d.md](../docs/native-2d.md).

M10 adds five SpatialSample/SpatialMemberCase/SpatialSubmember/SpatialCaseResult/SpatialRawData schemas (**66 total**). RawResult.spatial_data is optional and absent values serialize away; legacy native/plan/canonical hashes remain intact. SolverCapabilities can declare raw_schema_version, and the planner freezes the actual spatial schema with its recovery version. Public raw DTOs contain no Pynite classes. They retain upstream section signs and joint/released-internal displacement distinctions for M11; quality_certified is fixed false. See [pynite-3d.md](../docs/pynite-3d.md).

Schema version `fea-model/1.0` is independent of frontend v1/v2 and API v1. Generate committed JSON Schema using `python scripts/export_contracts.py` from backend. Contract tests compare the committed schema to the real classes and validate the architecture's cantilever fixture.

`CanonicalModel` is a structurally complete input, not numerical certification. Call `reference_issues` for localized cross-reference errors; M07 adds geometry, active DOF and physical/analysis checks. Incomplete sources belong in an import draft with issues, never a fake complete revision. Unknown schema versions fail `SCHEMA_VERSION_UNSUPPORTED`; future migration functions must be explicit.

Hash `fea-canonical-json/1` uses UTF-8, sorted keys, Python 3.12 shortest binary64 JSON, no rounding, normalized -0.0, entity collections sorted by ID. Ordered connectivity, curves, factor and component lists remain ordered. Source hash is over original input bytes; semantic hash includes normalized model plus canonicalizer version. This is **not** RFC 8785/JCS; other languages must match reference vectors before producing hashes. Stored canonical JSON is immutable bytes; callers should not treat Pydantic frozen containers as a deep persistence boundary.

Units: translations m; rotations rad; support forces N; support moments N*m; force density N/m³; surface traction N/m². Domain depends only on Pydantic/stdlib; does not import transport, database or engines.

Ports: M06 owns revision publication services using M04 RevisionRepository, M12 ArtifactStore, M13 JobDispatcher, M08 SolverAdapter. M02 froze minimal shapes; M08 re-exports the single complete protocol from solvers/base.py, adding initialize/validate/prepare/normalize_results and a prepared-input solve boundary. No real prior adapter implementation exists to migrate. M11 owns RawResult → normalized/quality-checked ResultBundle, including the adapter normalization boundary; M08 provides no implementation that certifies numerical results. Scope is always explicit; M05 authenticates and authorizes identity, never supplied by client JSON.

Capabilities are verified combination rules (dimension/formulation/analysis/constraints/loads/outputs), not "supports 3D" flags. No implemented solver is registered in P0. Dynamics/surfaces may be stored as typed inputs without execution support.

M11 adds shared policy/quality/normalization/provenance/control schemas and standalone ResultField (**78 total**). Optional normalized field extensions preserve legacy shapes/hashes. Frozen processor implementation/policy hash and numerical status are distinct from raw engine capabilities. See [shared protocol](../docs/postprocessing.md).

M12 adds ArtifactDescriptor and StoredObject (**80 total**). Descriptors exclude private keys,
store namespaces and URLs; ArtifactRecord stays an internal repository DTO. Existing ArtifactRef
and historical manifests remain readable. No job/result/file HTTP route is exported prematurely.
See [private storage lifecycle and cloud acceptance limits](../docs/artifacts.md).

M13 adds eight actual job/options/policy/event/lease/authorization/budget contracts (**88 total**),
and persists frozen plans through the existing plan/revision DTOs. Internal execution identity
and QueuePolicy are server/worker data, never submission JSON fields. No job/result/SSE route is
exported before M15. See [durable queue ownership and budget units](../docs/jobs.md).

M14 adds seven actual execution/result contracts (**95 total**): pure-data SolveContext and
ProcessLimits, phase-only ProgressEvent, ChildOutcome, ResultHeader, ProcessMeasurements and
PublishedResult. They contain no credentials or private storage keys. PublishedResult binds the
unique job/attempt/fence and final manifest, with explicit `jsonl/fea-result-field/1` field encoding.
Raw adapter postprocessor_version remains separate from frozen shared postprocessing settings.
These schemas do not imply HTTP routes; M15 owns those. See [Windows worker scope](../docs/workers.md).

M36 adds two operator backup contracts, `BackupManifest` and `BackupObject`
(**111 domain schemas**, **36 implemented HTTP paths**, **146 generated web
types**). The new HTTP operation is scoped result DELETE; backup, restore and
GC are separate local operator CLI commands. Backup manifests contain private
object keys and selected non-secret settings; they are not public API responses.
See [lifecycle and recovery](../docs/lifecycle.md). Frozen numerical and result
payloads retain their existing versions and hashes.

M19 exports 13 additional real command/template/proposal/capability contracts (**124 domain schemas, 40 implemented HTTP paths, 159 generated TS types**). There is no arbitrary patch/code input. BackupManifest version 1 preserves 0010/0011 schema epochs, with guarded forward-only restore into a fresh target. See [typed modeling](../docs/proposals.md).
# 2026-10-29 面单元契约增量

新显式矩形面 policy、三种实际 formulation、4/9 点 raw/字段、摘要九点身份及
物理输出约束由真实模型重新导出；204 domain schemas / 45 HTTP paths 不增加求解
路由。原 plane 和 MITC4 四点上限按 formulation 保留，不随薄板九点全局放宽。
见 [面单元契约](../docs/native-surface-behaviors.md)。

# M23 三角/一般 Q4 契约增量（2026-10-29）

实际重新导出 shell3/cst_membrane、新 policy、18/24局部raw槽与1/4/9点联合
拓扑验证；204 domain schemas、45 HTTP paths。旧 plane 和原矩形 policy 范围
保留，见[几何契约](../docs/native-planar-surfaces.md)。

