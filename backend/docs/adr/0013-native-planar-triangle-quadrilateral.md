# ADR 0013: native CST membrane and planar isoparametric quadrilaterals

The continuation on 2026-10-29 adds three-node CST Membrane and general convex
four-node Q4 Membrane / MITC4 Shell-Thick in Cartesian planes. Opt-in policy
`planar_surface_cartesian` leaves the two rectangle-only policies unchanged.
Adini Plate-Thin/Shell-Thin remain rectangular; triangle bending is not aliased
to a membrane or to a degenerate quadrilateral.

The CST uses linear barycentric shape functions, constant plane-stress strain,
and one centroid sample. Q4 uses the bilinear geometric map with its signed
Jacobian at every integration/tie point. MITC4 interpolates the covariant natural
shear components at opposing edge midpoints, then solves the Jacobian map for
physical local shear at the observation point. Reusing the old rectangular
physical shear interpolation on a skew element is incorrect.

Primary theory: [Bathe and Dvorkin (1985), general four-node formulation,
section and Appendix I](https://web.mit.edu/kjb/www/Publications_Prior_to_1998/A_Four-Node_Plate_Bending_Element_Based_on_Mindlin_Reissner_Plate_Theory_and_a_Mixed_Interpolation.pdf).
This is a linear flat isotropic implementation, not a nonlinear general shell.
No vendor source is copied. Independent patches, rigid modes, distorted mesh
convergence, physical resultants and production replay determine our acceptance.

Keep ordered input normals. Reject nonplanar, concave, crossed, collinear or
excessively distorted maps without taking abs(detJ), reordering nodes, inserting
drilling stiffness or adding supports. Three-node membrane provides only two
in-plane translations; general MITC4 retains five physical DOFs per node.
Uniform pressure/traction/selfweight integrate N*detJ, not area/4 on general Q4.

Extend compiled/raw topology for shell3, preserve each element's 1/4/9 sample
identity and n*6 local raw slots. Public fields distinguish cst_membrane and
shell3. Independently reconstruct mapped operators, covariant shear and loads
without numerical-kernel imports; preserve the existing frozen Worker and
publication path. Revision/engine/recovery/postprocessor pins change rather than
relabeling previous receipts. No dependency, migration, frontend or unrelated
business change is required.
