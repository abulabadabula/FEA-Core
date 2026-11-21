# ADR 0011: verified native flat rectangular MITC4 shell/beam statics

The continuation request authorizes the next native three-dimensional kernel
substage. Reuse the old shell code's membrane/bending/shear decomposition, but
replace its unverified shear interpolation, coordinate conventions and drilling
penalty with a precisely scoped, independently checked implementation.

Use Q4 bilinear membrane interpolation and the rectangular specialization of
MITC4 edge-midpoint transverse shear tying, with full 2x2 quadrature for membrane,
bending and assumed shear. The physical displacement is
`u(z)=u0+z*ry`, `v(z)=v0-z*rx`; the drilling rotation has no shell stiffness.
The isotropic homogeneous Mindlin shear correction is explicitly fixed to 5/6
by this formulation version, not inferred from a missing section property.

The primary theory reference is [Bathe and Dvorkin (1985)](https://web.mit.edu/kjb/www/Publications_Prior_to_1998/A_Four-Node_Plate_Bending_Element_Based_on_Mindlin_Reissner_Plate_Theory_and_a_Mixed_Interpolation.pdf).
The [OpenSees shell manual](https://opensees.berkeley.edu/OpenSees/manuals/usermanual/OpenSeesCommandLanguageManual.pdf)
is a separate formulation/ordering reference. No vendor implementation is imported
or copied and no upstream capability claim is treated as our numerical acceptance.

Register `native-shell-3d`, requiring frozen
`compiler.shell_policy="mitc4_rectangular_cartesian"`. Only explicit ordered
rectangles parallel to XY/XZ/YZ, isotropic elasticity, `Shell-Thick`, signed static
cases and compatible explicit shared-node spatial EB frames are enabled.
`Shell-Thin`, `Plate-Thin`, `Membrane`, triangles, distorted/warped quads, oblique
production planes and MPC are rejected. They are not aliases of this formulation.

Each shell activates all three translations and only its two tangential global
rotations. At shared nodes the union of physically supplied DOFs is assembled;
frames retain their six DOFs and shell drilling never supplies missing stiffness.
No fictitious support, weak spring, penalty, automatic node merge or undeclared
edge tie is introduced. An unconstrained joint rotation remains a solve failure.

Preserve the default compiler/revision bytes by omitting the new policy when
`reject`. Introduce explicit normal pressure (Pa, positive along minus the ordered
normal), distinct from vector surface traction (N/m2). Shell selfweight integrates
`rho*t*g`; plane body-force semantics remain unchanged. Publish exact local Gauss
positions, normal/axes, membrane forces, bending moments, transverse shear and
top/bottom in-plane stresses through the existing result pipeline.

The independent postprocessor reconstructs discrete operators and loads without
calling either numerical solver, verifies raw values and physical balance, and
preserves unavailable drilling DOFs and surface-side metadata. Solver success
alone cannot publish results. Existing plans retain exact-pin failure semantics;
the new shared postprocessor pin requires new plans rather than relabeling history.

Acceptance requires membrane/bending/shear patches, rigid modes, thickness/mesh
convergence, continuum strip/Navier checks, normal reversal, rotation covariance,
beam-shell transfer, corruption rejection, actual isolated Worker and real
PostgreSQL publication/query/permission tests. Runtime support and remaining
capabilities are recorded separately in the M23 implementation note.
