# Mixed plane/member production



M20 extends the explicitly configured `native-plane-2d` engine to CST/Q4 plane

stress/strain with 2D Euler–Bernoulli frames and axial trusses. Existing pure-plane

and `native-2d` rules retain their own scope. This is shared translation coupling;

rotation restraints must come from actual model supports/connections. Membranes

supply no RZ stiffness, and a real mechanism still fails.



## Whole-model capability and execution



`native-mixed-plane-linear/1` covers the entire model, not a union of unrelated

rules. Its optional `requires_any_elements` capability condition requires at least

one declared frame/truss formulation. Empty conditions are omitted from legacy

JSON. The plane adapter additionally requires at least one CST/Q4 cell, so a

member-only model cannot enter through this engine. Pure-plane rotation/member

outputs continue to fail preview. Native frame and Pynite engines continue to

reject surface models. The registry runs the pure and mixed analytical suite

`native-plane-analytic-acceptance/2`; a failed mixed reference prevents advertisement.



Supported frozen inputs include nodal forces/moments, uniform member loads in local

or global axes, plane body forces, edge traction, self-weight, prescribed values,

RZ end releases, and declared model linear combinations. `member_stations` is a

strict integer 2–101, default 11. It is resolved into the frozen solver settings

and the portable request hash used independently during normalization. At most

100,000 member samples across all selected cases are accepted, alongside the

existing DOF, plane point, memory and normalized row limits.



HTTP planning validates and compiles; numerical solution remains in the installed

isolated Worker child. Raw revision/compiled/request hashes, exact case order,

plan, attempt, engine, adapter/recovery and postprocessor pins remain bound.

The parent validates the complete `PostprocessSettings` hash and artifact checksums

before the existing fenced transaction publishes one result. Historical plans

with different descriptors or implementation hashes require an explicit new plan.



## Shared result meaning



- Nodal translations use m; rotations use rad. Support forces use N and moments

  use N*m. Unavailable axes are null with false masks. RZ exists only where actual

  frame DOFs are active; free support components remain unavailable.

- Member fields reuse M11's local cut-face signs, released internal slopes,

  axial stress contribution, and polynomial recovery/control candidates. Station,

  source/subelement mapping, side, axes and coordinates are retained. There is no

  invented truss bending or full fiber stress.

- Plane stress/strain remains at unsmoothed raw integration points, with topology,

  formulation, point index, natural/global coordinates and positive integration

  measure. Plane strain includes sigma_zz. Tensor rows have no member station.

- Mixed normalization axes contain both station and integration_point. Summary

  `extrema_basis=member_polynomial_candidates_and_raw_integration_points` and

  `stress_scope=member_axial_only_and_plane_tensor_including_sigma_zz` explicitly

  describe the two field families. Plane extrema retain point controls; member

  extrema retain station controls, including extrema between sample stations.



The independent mixed checker reconstructs plane and member contributions before

shared export, including released DOFs, consistent loads, recovered fields,

force/moment equilibrium and condensed nodal energy. It does not call a solver or

make a dense global matrix. Reusing the existing member row serializer does not

replace the independent quality checks. Failure/warning status is preserved and

the Worker publication gate remains in force.



## Boundaries and evidence



Additional postprocessing combinations and envelopes remain unsupported for plane

and mixed production; HTTP rejects them before creating a job. Declared model

linear combinations are solved and checked. General MPC, moment-transferring

frame/plane joints (M22), shells and nonlinear analysis are outside this rule.

Numerical quality is not a design-code, stability or mesh-convergence certificate.



See [stage note](../implementation-notes/M20-mixed-production.md) and

[repeatable installed examples](../examples/plane-mixed-production/README.md).

Current M20 acceptance is in the [derived stage note](../implementation-notes/M20-derived.md);
no M21 capability is enabled. The 3D kernel stays pinned to

PyniteFEA 3.2.0, with user-owned 3D integration deferred to M24.

