# R11-S2: opt-in native modal backend

R11 is PARTIAL until the minimum request/result UI and its actual browser
workflow are verified. This increment connects the existing PostgreSQL plan,
analysis queue, Windows isolated numerical child and atomic publisher to distinct
modal results. It does not create another queue or a synchronous solve endpoint.
Current acceptance and outstanding scope are recorded in
[R11 notes](../../plans/native-completion-2026-11-01/implementation-notes/R11.md).

Enable `native-modal-3d` explicitly in the existing `solver_allowlist`.
For a new, empty local installation, `fea init --solver native-modal-3d` accepts
it. Other installations keep their current allowlist. Startup runs analytical
tip-mass, eccentric diaphragm and beam/shell mass checks, independent modal
quality and an actual prepare/raw/normalize adapter roundtrip before advertising
`native-dense-modal-spatial/1`. The receipt pins the checks that passed rather
than arbitrary last bits or the orientation of a repeated eigenspace. The frozen
input separately pins all application source bytes.

Use the existing revision and plan endpoints. Modal inputs are an explicit
plan-side mapping; `case_id` must be distinct from existing compiled static
cases. Canonical dynamic definitions are not stripped or silently replaced by
static cases. Unverified canonical dynamic definitions continue to reject.

```json
{
  "analysis": {
    "kind": "modal",
    "case_ids": ["modal:1"],
    "output_fields": ["modal_summary", "modal_shape"],
    "wall_time_seconds": 60.0,
    "memory_mib": 512.0
  },
  "solver": {"allowed_engines": ["native-modal-3d"]},
  "settings": {
    "compiler": {
      "constraint_policy": "spatial_rigid_3d",
      "shell_policy": "planar_surface_cartesian"
    },
    "modal": {
      "case_id": "modal:1",
      "mass": {"nodal": [{"node_id": "node:j", "mass_kg": 1000.0}]},
      "settings": {"modes": 3, "max_reduced_dofs": 600}
    }
  }
}
```

The node must exist in the frozen revision. Mass may instead/also select explicit
element self mass or positive signed load projections with a declared unit
projection and `gravity_m_s2`. The plan freezes resolved contributions, source
revision and mesh lineage, complete compiled contents, exact homogeneous MPC,
DOF ordering, dense settings and implementation/quality versions. Do not add
static `postprocessing` settings to a modal request.

Submit the returned plan using the existing expected plan hash and idempotency
key. The normal lease, deadline, reauthorization, cancellation and fencing rules
apply. The isolated child resolves the same frozen mesh/compiler/adapter, runs
the native modal kernel and the [independent quality gate](modal-quality.md).
The parent checks immutable raw/summary/DOF/shape provenance before staging the
same three artifact kinds. The existing final transaction decides publication
versus committed cancellation, revoked authority, expired lease or stale fence.

Modal output uses `fea-modal-result-set/1`, `ModalResultHeader` and
`ModalProvenance`; it is never a static `ResultBundle`. Its private float64
`fea-modal-npy/1` shape artifact is mode-major, with a bounded NPY header and
trusted per-mode checksums. Amplitudes are normalized shapes: translation unit
`1`, rotation unit `1/m`, maximum physical translation +1. They are not physical
displacements. Mode IDs such as `mode:1` are scoped to their immutable result ID.

All routes below start with `/api/v1/projects/{project_id}`:

| Method/path | Result |
| --- | --- |
| `GET /analysis-jobs/{job_id}/modal-result` | Typed modal overview after success |
| `GET /results/{result_id}/modal-summary` | Frequencies, periods, participation/effective mass, represented/accessible/captured mass, quality and frozen provenance |
| `POST /results/{result_id}/modal-shapes` | `{mode_id, offset, limit}`; at most 1000 DOFs per response |
| `GET /results/{result_id}/manifest` | Existing scoped artifact manifest |

Summary and shape responses are bounded to 1 MiB. A shape request reads at most
the 4096-byte header and one 6000-DOF float64 mode (48 KiB), verifies its trusted
checksums and rechecks authorization/result availability before return. No-store
responses, tenant/project scopes, credential revocation and result tombstones
apply. Static summary/query/export endpoints reject modal data explicitly.
There is no modal CSV/JSON export or animated mode viewer in this increment.

Python SDK: `FEAClient.modal_result`, `modal_summary` and `modal_shapes` with
`ModalShapeQuery`. The web `FEAApi` exposes corresponding distinct methods and
generated modal contracts. Existing static methods retain their types.

Backup reference inventories and restore parse both static and modal result
sets, retain the same manifest/shape/raw artifact references and preserve frozen
modal plans. Restoring rotates credentials using the existing recovery path.
The SQL result-set/fencing schema remains head `0012_result_exports`; payload
polymorphism does not require a migration. Static source/data formats remain
readable. The implementation source hash now excludes packaged `_migrations`
copies, so identical development and noneditable application sources produce
the same modal implementation hash; migration files are audited separately.

Limits remain 600 reduced DOFs by default, 1200 explicitly, 256 modes, 6000
physical DOFs, 2000 elements and 32 existing compiled static cases. No artificial
mass/stiffness, massless-DOF deletion or sparse-scale qualification. Shared
assembly and independent quality retain the existing mass integration and MPC
semantics. Windows process isolation is the executed target; Linux typing alone
does not qualify Linux execution. See the local advanced contract for physical
formulation limits, including lumped translational surface/beam mass.
