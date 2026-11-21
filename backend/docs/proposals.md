# Typed commands, reviewable proposals and frame templates (M19)

This module edits immutable model versions through the existing authorization,
revision repository and branch CAS. It does not run analysis, call an LLM or
execute expressions, Python, SQL or arbitrary JSON patches. Numerical
capabilities and PyniteFEA 3.2.0 retain their existing acceptance boundaries.

## API and permissions

All routes are scoped under `/api/v1/projects/{project_id}`:

| Operation | Route | Current permission |
| --- | --- | --- |
| Inspect command/template support | `GET /model-command-capabilities` | `model:read`; required tables/grants must actually exist |
| Create a preview record | `POST /branches/{branch_id}/model-proposals` | `model:write` |
| Read immutable review data | `GET /model-proposals/{proposal_id}` | `model:read` |
| Apply reviewed candidate | `POST /model-proposals/{proposal_id}/apply` | `proposal:apply` and `model:write`, checked again |

Protected supports, constraints, materials, loads/patterns/cases/combinations,
mass/functions and model settings additionally require current `project:manage`
when applied. Moving a supported/constrained/loaded node and changing a section
assignment to another material also trigger that protection. The server computes
these domains from actual before/after data. Request JSON cannot grant actions,
remove protected domains or supply a trusted tenant/principal. Project/model
deletion and current credential/member revocation remain authoritative.

Preview persists an append-only candidate record; it does **not** add a formal
revision, move head or solve. Its response contains the scope, base hash, exact
commands/parameters, candidate/hash, entity diff, issues, repair suggestions,
source document/profile and a checksum of the entire review record.

Example using an existing canonical beam and its current strong branch ETag:

```json
{
  "base_revision_id": "BASE_REVISION_UUID",
  "expected_head_etag": "\"branch:BRANCH_UUID:CURRENT_VERSION\"",
  "commands": [{
    "op": "MoveNode",
    "node_id": "node:2",
    "expected_coordinates": [3.0, 0.0, 0.0],
    "coordinates": [4.0, 0.0, 0.0]
  }]
}
```

Apply the returned ID with both `If-Match` equal to that reviewed ETag and a
bounded caller-owned `Idempotency-Key`. Application locks that scoped proposal,
recomputes integrity/protection/validation, checks current head/base and creates
revision, CAS head and immutable application receipt in one transaction. Any
failure rolls everything back. Concurrent different proposals cannot overwrite
the winner; no unsuccessful candidate revision remains orphaned.

Replaying the same proposal/key/principal returns the original receipt, even if
head has since advanced, after rechecking current authorization. It does not move
head again. A different key for an applied proposal, or reuse of a key for another
proposal, conflicts. A stale ETag for a new application returns 412; missing
`If-Match` returns 428. Command prevalue conflicts and edited template preimages
also return 412. Validation/reference errors block application with 422.

## Finite command boundary

| Command | Explicit data/precondition |
| --- | --- |
| `AddNode` | New globally unique ID and finite SI coordinates |
| `AddFrame` | Frame2D/Frame3D object, endpoints and existing compatible section |
| `AssignSection` | Element ID, expected old section and new section |
| `SetSupport` | Node ID, expected old support or null, explicit new support or null |
| `CreateLoadCase` | New static-case ID and explicit existing pattern factors |
| `MoveNode` | Node ID, expected coordinates and new coordinates |
| `RemoveNode` | Node ID and expected coordinates; final references must remain valid |

Commands run on a separate copy. A batch may introduce and reference new entities,
but its complete candidate must pass final reference and current M07 deep checks.
There is no cascade deletion or inferred material, support, load or constraint.
Unknown/system fields are rejected. Commands always use canonical SI; template
length normalization is the separate, explicitly versioned boundary below.

Modeling publication retains `analysis_ready=false`. Warnings such as unspecified
supports are visible; a geometry revision is not evidence of numerical readiness.
Plans, capabilities, job authorization and quality checks remain required.

## Versioned geometry template

`template` may replace or accompany `commands` in the preview request. Specify:

```json
{
  "template_version": "orthogonal-frame/1",
  "joint_policy": "shared-node-rigid",
  "dimension": 2,
  "prefix": "building",
  "length_unit": "m",
  "spans_x": [4.0, 5.0, 6.0],
  "spans_y": [],
  "storey_heights": [3.0, 4.0],
  "origin": [100.0, 0.0, 0.0],
  "beam_section_id": "EXISTING_FRAME_SECTION",
  "column_section_id": "EXISTING_FRAME_SECTION",
  "parameter_source": "Explicit reviewed synthetic geometry"
}
```

The version defines orthogonal positive-axis beams, columns, shared rigid joints
and zero member roll. `joint_policy` must be explicitly supplied. 2D is XY/Y-up
with no Y-grid spans; 3D is XYZ/Z-up and requires explicit Y spans. Sections must
already exist in the base model and have suitable material/properties. Supports
and loads are not generated: provide authorized, explicit commands if known.

All lengths, including `origin`, use the declared `m` or `mm`. Each length is
converted before coordinate accumulation. Equivalent m/mm inputs produce the
same geometry; full candidate hashes can differ because input-unit/provenance
metadata is intentionally retained. There are no user expressions or local axes
guessed from old input. Limits are 20 spans/heights per axis, 10000 generated nodes,
30000 frames, 1000 explicit commands, 10 MiB source and 32 MiB proposal payload,
in addition to existing HTTP admission/body limits. Large-model performance is
not certified by these bounds.

For two storeys and three X spans, 2D generates 12 nodes and 14 frames. With one
explicit Y span, 3D generates 24 nodes and 36 frames. These counts and axis
directions have independent tests, including exact m/mm geometry equality.

Parameters/version/source are saved in canonical `metadata.m19_templates`.
Reusing the same prefix generates a new reviewed diff, after regenerating and
checking the previous geometry against the base. Hand edits to that preimage
return `TEMPLATE_BASE_CHANGED`; use explicit commands or a separately reviewed
new prefix. References to removed nodes/frames are never silently removed.

Original properties, loads, constraints, groups and the complete source library,
including unassigned library entries, survive template changes. New edited
revisions use `proposal-canonical/1`, an explicit source envelope containing the
canonical model, full library and base source hash. It is not a frontend import
profile. The original source bytes remain in the immutable base revision.

## Rule review and version-based undo/redo

Current M07 checks cover references, properties, geometry and support/constraint
conflicts. Additional checks report coincident IDs, orphan nodes, misalignment
with declared template levels and multiple self-weight contributions. No weight
is removed and no supported/loaded duplicate node is automatically merged.
Safe orphan removal and level alignment are offered as typed `repair_commands`;
the caller must create/review/apply another proposal. Ambiguous engineering
repairs require explicit user values.

For undo or redo, create a new proposal with current base/ETag and
`restore_revision_id` pointing to a version of the **same** scoped model. This
cannot mix with edit commands/templates. Review and application create another
revision, preserving the selected version's exact source/profile, canonical data
and library while retaining history. No in-place mutation or blind head rewind
is used.

## Migration and backup compatibility

`0011_model_proposals` is additive. Existing installations use the separate
operator migration function and grant their API role SELECT/INSERT on
`fea.model_proposals` and `fea.proposal_applications`. Never grant this to the
numerical worker. Fresh initialization/restoration provisions these explicitly.
The command-capability route returns 503 until actual tables/grants are available;
API startup does not migrate or infer private role names.

The version-1 backup manifest retains its actual source schema. Known 0010 and
0011 databases can be backed up; unrelated schemas are refused. Restore verifies
the archive head and performs packaged additive upgrades **only inside the new
isolated target** using its guarded operator transaction, then provisions current
roles. Source database/archive remain intact. A real 0010 archive/model restore,
old-token rejection and subsequent 0011 proposal application are tested. Other
schema epochs require their own explicit compatibility acceptance.

See [local recovery and custody boundaries](lifecycle.md) and
[M19 implementation evidence](../implementation-notes/M19.md). Windows local
execution is the tested target; Linux runtime/cloud, M29/M30 integration and
broader command/template/automatic-repair families are separate acceptance work.
No whole G2/Agent/optimization release follows from these modeling interfaces.
