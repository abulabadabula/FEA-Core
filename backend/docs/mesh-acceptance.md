# M21 scope and requirement matrix

Current closure audit: **READY_FOR_REVIEW** for the bounded 2D scope; not user-ACCEPTED.
Final receipts: 1150 ordinary tests, 68 real PostgreSQL tests and 28 direct analytical
replays, with the current installed source pin verified.
The implementation scope is validated explicit 2D planar meshes and bounded simple
planar generation. Optional holes/arbitrary CAD and later 3D shell/MPC extensions
must not be inferred from this module's status.

| Prompt requirement | Delivered behavior | Executable evidence |
| --- | --- | --- |
| S1: explicit cells, then simple domains | Explicit CST/Q4; rectangle and boundary generation; profile-specific prerequisites | `test_discovered_profiles_execute_their_advertised_topologies`; generated concave rectangle-union test |
| S2: physical geometry and quality | Areas/lengths, direction, Jacobians, aspect/degeneracy/connectivity; scale/ULP tolerances; finite-coordinate range diagnostics | Scale/offset, invalid geometry, nonplanar, hole rejection and numeric-range tests |
| S3: compatible interfaces and breakpoints | Shared FE nodes on common edges; source member/node/load/section stations; outer releases and intensity preserved | Shared-interface/multi-region member tests; section/load and point-moment test; release/intensity tests |
| S4: source/FE/render and result identity | Forward/reverse ownership; coordinate provenance; distinct rendering topology; original member length/child/side and region cell/point identities | Mapping, rehashed provenance, original-member queries and signed envelope tests |
| S5: deterministic versioned immutable inputs | Settings/seed/source/code pins and hashes; private M12 publication; exact frozen plan/Worker replay and publication fencing | Determinism/cache tests; real SDK/Worker cases; corruption/revocation/foreign-tenant tests; no-artifact failure tests |
| S6: external mesher integration when selected | No external mesher is selected; bounded standard-library generation is in-process | Not applicable; no external mesher/version/license/deployment claimed |

The four mandatory acceptance criteria map onto these deliveries:

| Acceptance criterion | Evidence |
| --- | --- |
| Determinism, unchanged source revision, size/version cache invalidation | Settings/seed and permutation tests; real immutable revision tests; frozen-input replay/context checks |
| Adjacent regions and boundary beams actually connect | FE edge/node ownership assertions, shared-interface and multi-region chains, analytical mixed patches and Euler–Bernoulli references |
| Unsupported domains are explicit | Capability profile list plus stable diagnostics for holes, single-cell concavity, nonplanar/degenerate domains, embedded/crossing members and resource/numeric limits |
| Refinement and FE/render separation | Independent quadratic body-force convergence for CST/Q4; explicit/generated refinement tests; FE/render namespace checks |

`examples/mesh-acceptance/generate_evidence.py` requires successful actual named
tests for each applicable row. It verifies the current 179 application sources
against the non-editable runtime, copies ordinary/PostgreSQL receipts and actual
database observations, and reruns 28 independent affine cases across all supported
profile/topology/formulation/member combinations. Direct offline examples and
installed database Worker executions are identified separately.

The numeric-range HTTP cases also traverse source publication. They exposed an
existing JSONB projection mismatch for scientific numbers expanded to integers.
The minimal decimal/type comparison fix retains original source bytes, profile,
ETag, branch/base, transaction and authorization checks. The final database
selection includes all 28 existing publication cases to cover those guarantees.

`READY_FOR_REVIEW` for this bounded module does not assert user acceptance, open
M22 or M23 capabilities, approve G1/G2, or establish Linux/cloud/S3/large-export
readiness. PyniteFEA 3.2.0 remains the current 3D kernel, and the user's own 3D work
remains M24 DEFERRED. Historical native Windows crash root cause remains unconfirmed.

See [profiles and limits](mesh-profiles.md), [evidence bundle](../examples/mesh-acceptance/README.md)
and [current closure note](../implementation-notes/M21-acceptance.md).
