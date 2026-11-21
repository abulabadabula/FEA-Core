# M21 — Unified acceptance and scope closure

Final status: **READY_FOR_REVIEW** for the bounded 2D module, not user-ACCEPTED. Date: 2026-10-27.

All prompt steps and mandatory criteria are reconciled in the [matrix](../docs/mesh-acceptance.md) and [current receipt](../examples/mesh-acceptance/acceptance.json). Final code: 1150 ordinary tests (187 meshing; 25 new profile/range and 8 projection cases), 68 real PostgreSQL cases (40 mesh + all 28 publication cases), 70 frontend and 5 actual API-example tests, local build, 179-source strict win32/linux types and Ruff/format, 158 schemas/44 paths/193 TS types, offline base31/full52 smoke all passed. JUnit ordinary 254.284s, PG 269.044s; no failures/errors/skips. Actual Linux isolation/full database/TCP/browser/cloud were not rerun or claimed.

The generator reran 28 direct affine references, captured all profile/topology/formulation/member combinations and preserved actual installed Worker contexts/observations, numeric-range HTTP/SDK observations and JUnit/runner receipts. Source tree and installed application tree are `sha256:7b7a44df8c23f34ac2e53451976190b1f9b246460e58ee7a32d13b1dddedd99d`. The six context and four boundary Worker cases are actual isolated database runs; direct offline examples do not claim publication/isolation.

Final successful run: run-02ef85d5b8e747d29672e73e1dff74cc, stopped/data removed, postgres0. Six initial JSONB projection failures and the first combined 67-pass/1-empty-Worker result retain failed data. Kernel-Power Connected Standby timestamps align with the 2128.315s/679.745s outliers; exact Worker return path was not traced. Unchanged code/limits passed the full repeat. This does not resolve the historical native Windows crash root cause. No Worker/lease/fencing, assertion, power configuration or isolation/resource limit was weakened.

M21's first planar scope is closed as defined by its prompt; unsupported domains remain closed. No dependencies, migration, phase venv, commit, push, deployment, new chat or subagent. Next M22 starts with Equal constraints. M24 own 3D remains deferred and Pynite engine/mathematical kernels are unchanged.

## Implementation and diagnostic history (states below are historical)


Status: **IN_PROGRESS**. Date: 2026-10-27. Overall M21 remains PARTIAL until the
current code, installed package, profiles and final receipts have been reconciled.

The module prompt defines first delivery for validated explicit planar meshes and
supported simple planar domains. Its optional hole/arbitrary-CAD support requires
separate verification. A closure audit maps all six steps and four acceptance
criteria to the existing implementation and named executable tests. The final
matrix and current code pin will be recorded in examples/mesh-acceptance.

The audit found ambiguous discovery: legacy capability fields describe explicit
validation and the default rectangle generator, while the boundary profile permits
coarse source geometry. Added a per-profile descriptor with source domain,
topologies, member placement, subdivision, compilable-source and size requirements.
Historical payloads without descriptors remain empty. The authenticated API and
Python SDK expose the same actual descriptors; existing fields remain compatible.

It also reproduced arithmetic failures from finite inputs: a 1e160 m square can
overflow squared geometry, and opposing 1e308 m coordinates overflow their span.
The common mesher preflight now rejects spans beyond sqrt(float64_max)/16 before
profile dispatch. A finite failed report locates the original bounding nodes with
MESH_NUMERIC_RANGE; publication cannot stage an artifact. No source coordinates,
loads or supports are modified, and accepted normal scales retain their prior
quality tolerances. See docs/mesh-profiles.md for the numerical boundary.

187 mesh tests passed, including 25 new profile/range tests. A preflight of the
evidence generator ran all 28 direct analytical profile/topology/formulation/member
cases: maximum stress error 9.322320693172514e-12 Pa and axial-force error
4.618527782440651e-14 N. These are direct offline examples, not database/process
acceptance. Final ordinary, PostgreSQL, frontend, installation and static evidence
is being collected. The six new real PostgreSQL cases test SDK/HTTP discovery,
extreme coordinate rejection, unchanged revisions and no reserved artifacts.

No external mesher or dependency was added. Mathematical kernels and Pynite engine
are unchanged; own 3D integration stays M24 DEFERRED. M22 is not started during this
audit. Keep existing G1/G2, actual Linux isolation, cloud/S3 and large-export limits.

The first six real database checks failed before reaching meshing. JSONB expanded
scientific numbers into integers; direct Python float/int comparison then falsely
reported that an unchanged draft had changed. The minimal publication integration
fix compares numeric projections using their JSON decimal values and preserves
boolean/string/array/object identity. It retains the separate source-byte, profile,
ETag and branch/base checks. Eight new numeric/type tests plus the profile and
existing publication contracts passed (47 total). All 28 existing real publication
tests will be included in the final database suite. The failed run
run-3e5102e0c5824b7bbb5e29199e4181d3 is stopped with diagnostic data retained.
