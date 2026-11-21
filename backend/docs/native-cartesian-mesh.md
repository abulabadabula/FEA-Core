# Native Cartesian plate/wall mesh

R10 extends the existing immutable mesh workflow with `structured-cartesian/1`.
The earlier `explicit-planar/1`, `structured-rectangle/1` and
`structured-boundary/1` profiles retain their own geometry requirements. Read
`GET /revisions/{id}/mesh-capabilities` and its per-profile discovery fields;
the legacy top-level `holes=false` describes the earlier planar profiles.

The selected domain is an ordered, axis-aligned rectangle: XY in 2D and XY/XZ/YZ
in 3D. Four-node plane stress/strain and the existing verified native Membrane,
Plate-Thin, Shell-Thin and Shell-Thick formulations remain distinct. The legacy
generation setting `output_topology="plane4"` selects the four-corner grid;
the native compiler produces `plane4` in 2D and `shell4` in 3D. Display triangles
are never submitted as finite elements. Rotated in-plane rectangles, tilted
surfaces, arbitrary CAD, curved surfaces and nonmatching ties are outside this
generation profile, even where another native explicit formulation can handle
a wider geometry domain.

Grid stations use exact rational representations of the supplied float64
coordinates. The deterministic station union includes subdivisions at the
requested maximum edge length, retained source nodes, opening edges and declared
story elevations. Matching full or partial plate/wall boundary contacts receive
the same stations. Every source node retains its ID and coordinates. Distinct
coincident IDs are rejected, including near coincidences within the declared
quality tolerance; no tolerance-based node merger or automatic tie is added.
Interior surface crossings and positive-area overlap are rejected. The final
explicit Cartesian gate checks every FE edge for hanging nodes, cell quality,
members, connected components and the unchanged compiler's reference/physics
rules within the declared work budget.

Boundary frame2d/truss2d/frame3d members must lie on outer region edges. Their
generated spans cover the full original length with original section,
formulation, rotation, stiffness modifiers and outer end releases. Source nodes
also provide explicit section/load discontinuity stations between separate
members. Uniform intensities are copied to each child without changing their
units or resultant. Frame3D end offsets/rigid lengths are explicitly rejected by
this generator; their split kinematics are not guessed. Freestanding exterior
members/anchors, interior beams and opening-boundary beam generation are not
part of this profile.

Each source `Surface.openings` entry has a stable ID and four metre distances:
`u_min_m`, `u_max_m`, `v_min_m`, `v_max_m`. The u direction is ordered edge 0→1
and v is edge 0→3. Up to 32 separated, positive rectangular openings must lie
strictly inside the outer rectangle. Touching, overlapping, boundary-crossing,
degenerate or outside openings fail with located quality issues. No artificial
loads or restraints are created around an opening. Distributed surface/body
loads retain their intensity on the remaining cells; removed area carries no
load. Outer edge tractions retain their original edge identity. Nodal loads,
supports and MPCs retain their original physical nodes; a source node removed
by an opening is rejected. New nodes never inherit supports or MPC membership.

Group element references and wall-pier membership expand through the frozen
source-to-child mapping. Node references, stories, monitors and constraints
remain explicit. A missing pier source or membership exceeding the existing
2,000-element pier contract is a quality rejection. Mesh and solver budgets
remain separate: a quality-passed mesh does not certify stability or fit the
selected native solver's DOF/element/observation budgets.

Preview is `POST /revisions/{id}/mesh-validation`; explicit approval publishes
the existing private artifact through `POST /revisions/{id}/meshes`. The frozen
mesh binds the source revision, settings/tolerances/seed, generator and
implementation hashes, interpolation provenance, source/FE/render mappings and
member spans. Seed changes the hash without randomizing this deterministic grid.
Planning and the isolated Worker independently replay that artifact. Only the
verified native plane, shell and connected static engines are eligible. The
mesh owns compiler geometry settings; separately reviewed prescribed values are
allowed only through the existing physical-restraint validation.

Unmeshed surfaces with openings fail compilation with `MESH_REQUIRED`; legacy
generators cannot silently analyse their full outer rectangle. Original-object
surface results preserve the FE cell/analysis identity, coordinates, local axes,
integration measure and top/bottom. Member stations return to the original span
with distinct FE subsegments. Normalization binds the source revision and the
same frozen mesh used by the Worker, including for connected building results.

The shared left-hand analysis workflow edits mesh parameters and opening bounds
as one ordinary model/history change. Import, export, save, Undo and Redo retain
them. Preview shows actual FE edges and source/FE/member-span details, requires
explicit approval and then the existing analysis-plan review. Preview approval
is scoped to the current identity/project/revision/source. Source cutouts use
SVG/Three.js display geometry only. The preview displays at most 2,000 edges
with an explicit truncation notice; the complete mesh remains in its bounded
artifact. No toolbar or right-side property-library redesign is introduced.

Numerical receipts distinguish A matching topology/member preservation from B
opening area/force/moment/support scope. Affine membrane patches use three mesh
sizes and an independent constitutive expectation. Small synthetic opening
specimens use rectangle subtraction and centroid integrals; these checks are
not an engineering-scale convergence or arbitrary-opening certification.
Current test outcomes and platform limits are recorded in the
[R10 implementation note](../../plans/native-completion-2026-11-01/implementation-notes/R10.md).
