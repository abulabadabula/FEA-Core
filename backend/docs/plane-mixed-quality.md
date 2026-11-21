# Mixed planar member/continuum recovery and independent checks

This M20 substage adds portable **offline** frame2d/truss2d + CST/Q4 recovery.
The subsequent [mixed production stage](plane-mixed-production.md) uses these
independent checks before shared normalization and Worker publication. This page
describes the portable/offline boundary: its report continues to declare
`publication_ready=false`. The existing frame/Pynite engine rules remain unchanged
in scope, and no rigid membrane/frame joint is enabled.

`fea plane-solve` now exports `PlaneSolveResult.members` for mixed models using the
same `NativeMemberResult` serializer as `native-2d`. Each member retains its source
and analysis IDs, node ordering, physical local axes, length/rigidities, end releases,
original local stiffness and each case's recovered local displacements, end actions,
consistent loads, condensed effective loads, local distributed density and samples.
Members and planes belong to the same full global DOF map and case vectors.

Raw member samples use the established native convention: local x from i to j,
counterclockwise planar rotation, axial force/shear/bending moment and axial/transverse
displacements as defined by the native raw protocol. The independent checker converts
raw shear to the shared positive-x-cut convention when comparing fields. These are
member-local samples; integration-point continuum stress remains in global XY.

Request `member_stations` is a strict integer from 2 to 101, default 11. Its nondefault
value is part of the complete request hash. Default 11 is omitted from serialized
requests, preserving old request shape/hash. The empty `members` field is also omitted
for pure-plane results. Mixed export permits at most 100,000 member samples across
all requested cases, in addition to existing plane point/DOF/case budgets.

Enable the independently verified mixed checker explicitly in a settings file:

```json
{"allow_mixed": true}
```

```powershell
.\.venv\Scripts\fea.exe plane-solve examples/plane-mixed/q4-frame-plane-strain.request.json > raw.json
.\.venv\Scripts\fea.exe plane-check examples/plane-mixed/q4-frame-plane-strain.request.json --result raw.json --settings examples/plane-mixed/settings.json
```

Both commands remain offline and return `publication_ready=false`. The checker defaults
to pure-plane behavior and rejects mixed requests without this explicit setting.
Legacy mixed results without member recovery remain readable, but must be explicitly
re-solved to pass mixed checking; they are not silently upgraded or partially certified.

The checker imports no solver operators or factorization. It independently integrates
axial gradients and Euler–Bernoulli Hermite curvature/shape functions, condenses only
small local release blocks, and assembles the resulting member contributions with the
separate CST/Q4 operators in CSR. It rebuilds consistent member RHS values and physical
uniform-load resultants, then checks every member's identity, geometry, rigidities,
original stiffness, released local displacements, end actions, effective loads and
sampling grid/fields against the frozen physical model and global displacement vector.
Full global dense conversion is not used.

Translations and rotations use separate residual/reaction/boundary checks (N versus
N·m, m versus rad). RZ contributes a moment rather than a Y force in global balance.
Mixed stiffness discrepancies use work-conjugate diagonal normalization, avoiding a
large axial term concealing a rotational error. Square roots are taken before diagonal
products to avoid artificial intermediate overflow. Per-member errors are aggregated
by their worst value, so a later valid member cannot erase an earlier failure.

The energy comparison remains **condensed nodal energy**: integrated plane strain work
plus independently condensed member `uᵀKc u`. Distributed loads on released spans can
produce internal deflection/strain energy even when all retained nodal displacements
are zero. This report does not relabel condensed nodal energy as total physical member
strain energy. Recovered hinge slopes and field deflections are checked independently.

Shared UX/UY connectivity does not transfer a member's rotation into the membrane.
Only frame nodes carry RZ, and the existing solver still rejects a real free rotational
mechanism. Numerical checks do not establish convergence, engineering suitability or
design-code compliance. Plate bending, 3D shells, MPC/rigid joints and nonlinear behavior
retain their existing unsupported/deferred scopes. The 3D kernel stays pinned PyniteFEA
3.2.0; the user's own 3D implementation remains deferred to M24.

Schemas and generated client types must be updated for the optional new members and
request/check settings. Implementation pins change; old frozen plans are not rewritten.
Earlier example/result/revision evidence remains historical. See
[acceptance and samples](../examples/plane-mixed/README.md) and
[implementation note](../implementation-notes/M20-mixed.md).
