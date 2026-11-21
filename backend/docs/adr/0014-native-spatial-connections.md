# ADR 0014: exact spatial diaphragm/MPC and fully rigid frame ends

The user authorizes three-dimensional rigid diaphragms, beam-wall connections,
rigid end zones and eccentricities. Add the explicit `native-connected-3d`
engine and `compiler.constraint_policy="spatial_rigid_3d"`. Legacy 2D policies
and existing spatial engines do not acquire these capabilities implicitly.

Use original physical DOFs, homogeneous source MPC equations and explicit
prescribed supports. Sparse scaled elimination builds `u=Tq+u0`; assemble
`T.T*K*T` and `T.T*(f-K*u0)` once. Reject dependent/conflicting equations instead
of adding penalties, supports or dropping constraints. Independent checking
reconstructs source equations and verifies a nonsingular pivot submatrix, the
affine map, original equilibrium, support reactions and `C.T*lambda` actions.
The same congruence interface is available for future mass matrices, without
advertising modal analysis.

Diaphragms impose in-plane UX/UY about an explicit physical UX/UY/RZ reference;
slave rotations and vertical movement remain independent. Body permits an
explicit subset of slave DOFs with `u_s=u_r+theta_r cross delta`, with selected
rotations equal where they physically exist. Translation-only rigid patches
transfer beam-wall moments through force couples without inventing shell drilling
stiffness. Equal is limited to coincident nodes. Mixed/chained independent groups
are allowed; references must already possess their required physical DOFs.

Frame geometry explicitly specifies global insertion offsets and nonnegative
fully rigid end lengths. The shifted centroid line defines the actual beam axis;
shorten only its elastic part and generate exact six-DOF rigid-arm equations.
Original joint displacement, elastic-face internal rotation/release and original
support reactions remain distinct. Full-line uniform/selfweight loads are split
into elastic consistent loads and exact rigid-zone resultants at physical joints.
No distributed load is silently removed. Member stations are explicitly labeled
as measured from the elastic I face; rigid regions do not get interpolated beam
stress fields.

These are fully rigid six-DOF arms, not ETABS's partial bending/shear-only rigid
zone factor. No automatic size inference, partial rigid-zone factor, nonlinear
connection, arbitrary-axis diaphragm or semi-rigid spring is claimed. Primary
semantics references: [CSI diaphragms](https://docs.csiamerica.com/help-files/etabs/Menus/Define/Diaphragms.htm)
and [CSI end offsets](https://docs.csiamerica.com/help-files/etabs/Menus/Assign/Frame/End_Length_Offset.htm).
No vendor numerical implementation is copied.
