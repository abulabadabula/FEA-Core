# ADR 0015: explicit effective stiffness and exact spatial Timoshenko statics

The second user-authorized step is effective concrete stiffness and production
Timoshenko capability, after spatial MPC/connections. Extend only the native
connected 3D path and necessary contracts/compiler/independent recovery.
Existing EB defaults, physical dimensions, densities, selfweight and old engines
remain unchanged. Bump the connected adapter/recovery identity; frozen old plans
must not silently run under a different pin.

Use per-element explicit reduction factors (0 < factor <= 1), with a required
user assumption/basis. Do not infer code-prescribed cracked-section values or
multiply section-level and object-level modifiers. Separate EA, EIy, EIz, GJ,
GAy, GAz, and shell membrane/bending/transverse shear. Preserve symmetry and
positive constitutive energy: shell normal coupling is scaled by the geometric
mean of the two diagonal factors, i.e. D_eff = sqrt(F) D sqrt(F). This defined
energy convention is not a claim of exact CSI modifier equivalence. Modifiers
on absent strain channels are rejected. Surface stresses remain resultant-based
nominal stresses using the original geometric thickness, not crack/fiber stress.

Select frame3d.formulation="timoshenko" explicitly. Ay/Az are effective local
shear areas in m², already including shear correction; require both and explicit
shear_area_basis="effective_includes_shear_correction". Never guess kappa or
change the default EB formulation. Small-displacement Saint-Venant torsion and
uncoupled principal bending axes remain the scope; no warping, shear-center,
geometric/material nonlinearity or dynamics is advertised.

Use the existing exact phi stiffness, consistent full-span UDL, full K/f release
condensation and internal rotation recovery. Recover independent section
rotation and displacement slope (gamma = v'-theta_z, w'+theta_y). The solver
integrates exact equilibrium fields from original end actions; the independent
postprocessor reconstructs stiffness/load using integrated complementary
flexibility, not solver phi formulas or its element functions. Include shear
compliance in recovered fields and rotation extrema. Apply the same rigid-arm
and diaphragm affine map once; preserve source loads on rigid zones.

Acceptance: six-axis compliance, deep/slender limits, fixed/simple/released UDL,
rotated anisotropic sections, modifier-channel separation, mass/weight invariance,
surface patches and nominal resultants, mixed beam/wall connections, raw
tampering, frozen adapter/CLI/isolated Worker and actual PG publication.

Primary context: [CSI property modifiers](https://docs.csiamerica.com/help-files/etabs/Menus/Define/Property_Stiffness_Modification_Factors_Form.htm).
No vendor numerical implementation is copied. Subsequent building summaries,
mass/modal, P-Delta and seismic analyses are separate steps.
