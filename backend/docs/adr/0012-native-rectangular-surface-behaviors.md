# ADR 0012: distinct rectangular membrane and Kirchhoff plate behaviors

The 2026-10-29 continuation adds real `Membrane`, `Plate-Thin` and `Shell-Thin`
implementations to the native three-dimensional surface engine. They are not
aliases for the existing shear-deformable `Shell-Thick` MITC4 formulation.

Use full-integration bilinear plane-stress Q4 for Membrane, the nonconforming
rectangular Adini element for Plate-Thin, and their uncoupled flat homogeneous
combination for Shell-Thin. Adini uses the polynomial space
`P3 + span(x^3*y, x*y^3)` and vertex displacement and both slopes. Physical
rotations satisfy `rx=w,y`, `ry=-w,x`; integrate its curvature energy and
consistent transverse loads with 3x3 Gauss quadrature. No artificial transverse
shear stiffness or drilling stiffness is introduced. Kirchhoff shear resultants
are recovered as `div(M)`, not as a shear constitutive response.

Primary reference: [Gallistl, The Adini finite element on locally refined meshes
(2025)](https://users.fmi.uni-jena.de/~gallistl/publikationen/pdf/2025-g-adini.pdf).
The element is C0 and nonconforming in slope between vertices. This implementation
does not implement hanging-node constraints or infer convergence for distorted or
irregular meshes. The old selfcode's incomplete three-DOF Hermite product must not
be called a conforming BFS element: BFS needs an additional mixed derivative DOF.
No vendor code is copied and reference claims do not replace our numerical tests.

The new opt-in `compiler.shell_policy="rectangular_surface_cartesian"` supports
the four distinct behaviors. The earlier `mitc4_rectangular_cartesian` policy
continues to accept only Shell-Thick; default remains reject. Membrane activates
two in-plane translations, Plate-Thin the normal translation and two tangential
rotations, and the two shells their union. Production planes remain parallel to
XY/XZ/YZ, with ordered rectangles and compatible explicit shared-node EB beams.

Reject surface loads outside each element's physical displacement space,
including normal pressure/gravity on an unstressed linear membrane and tangential
traction/gravity on a pure plate. Frame connectivity does not make such loads
valid surface loads. Omit inapplicable result fields rather than publishing fake
zero stiffness/results. Label each formulation and actual quadrature point; keep
top/bottom identity. Independently reconstruct the thin interpolation using
explicit closed-form shape functions, not the numerical polynomial solve.

Frozen engine/recovery versions and shared postprocessor hashes change; old
receipts remain historical and old plans are not relabeled. No frontend, solver
dependency, database migration or unrelated business change is needed.
