# Pynite 3D raw adapter (M10)

This is a verified spatial Euler–Bernoulli **linear static subset**. It produces
`fea-pynite-raw/1.0`, with `result_stage=raw`, `quality_certified=false`, and no shared
postprocessor. M11 owns cross-engine signs, combinations/envelopes and quality certification.

## Installed upstream and dependency boundary

The optional extra pins **PyniteFEA 3.2.0**, Python >=3.11, MIT, verified against the
[official PyPI release](https://pypi.org/project/PyNiteFEA/3.2.0/), installed distribution
metadata/license and public source. Our project still requires Python 3.12 and pins NumPy
2.5.4 / SciPy 1.18.1. `uv.lock` contains the actual resolved artifacts, including wheel
SHA256 `3e2d0e8e294ac1b328c756349131596b39c4c4dfce3663ec3b53cbf16f6aa99b`.
The upstream license is installed as `pynitefea-3.2.0.dist-info/licenses/LICENSE`.

```powershell
uv sync --locked --extra pynite
uv run --no-sync fea solve-model examples/canonical/frame3d-cantilever.json --engine pynite-3d --request examples/plans/pynite-raw-request.json --revision-id 00000000-0000-0000-0000-00000000000a
```

Pynite's default hard dependencies include matplotlib and prettytable. Its package entry
point imports ShearWall, which imports `matplotlib.pyplot`, even when only FEModel3D is
used. This is an upstream packaging constraint: the adapter does not create figures, call
renderers, install `[all]`/VTK/PyVista/reporting extras, or require an interactive desktop.
For a headless environment `MPLBACKEND=Agg` may be selected by the operator. We do not
patch `sys.modules`, bypass dependency installation or rewrite upstream code to hide this
dependency. The base backend installation does not install the Pynite extra.

The registry stays empty by default. Explicit `FEA_SOLVER_ALLOWLIST=["pynite-3d"]` enables
the installed engine only after actual analytical acceptance. Both native and Pynite can be
allowlisted together; a single verified rule must cover the complete model/request.
Missing/changed installations are excluded or fail the exact frozen execution; no fallback
engine is selected during a solve.

## Public API mapping

The [official member documentation](https://pynite.readthedocs.io/en/latest/member.html)
and the installed, pinned `FEModel3D.py`, `Member3D.py`, `PhysMember.py`, `Analysis.py` and
`FixedEndReactions.py` are the implementation references. The acceptance evidence hashes
these upstream sources and our adapter sources.

| Compiled input/output | Pynite 3.2.0 public API | Boundary |
| --- | --- | --- |
| Active spatial nodes | `add_node(name, X, Y, Z)` | SI global XYZ; compiled node IDs retained |
| Material | `add_material(name, E, G, nu, rho)` | G explicit or E/(2(1+nu)); strict canonical consistency; rho=0 because compiled selfweight is already a load |
| Section | `add_section(name, A, Iy, Iz, J)` | No Iy/Iz swap or guessed J |
| Frame | `add_member(..., rotation=degrees)` | Physical member with verified compiled axes |
| Fixed support | `def_support(name, DX,DY,DZ,RX,RY,RZ)` | Each active node has six DOFs; no weak springs or removed mechanisms |
| Local release | `def_releases(name, six_i, six_j)` | Only RX/RY/RZ currently verified; positional order follows UX/UY/UZ/RX/RY/RZ |
| Nodal pattern load | `add_node_load(..., FX/FY/FZ/MX/MY/MZ, case=pattern)` | Global force/moment, original pattern identity |
| Uniform pattern load | `add_member_dist_load(..., Fx/Fy/Fz, q,q, case=pattern)` | Already compiled to local force per length; complete member |
| Static/linear-add case | `add_load_combo(name, factors)` | Expand the compiled DAG exactly once to pattern factors; only requested cases created |
| Computation | `analyze_linear(log=False, check_stability=True, sparse=True)` | No nonlinear/tension-only/P-Delta/modal path |
| Global data | `Ke`, `P`, `FER`, `D` | CSR K, f=P-FER, u, r=K*u-f, all reordered to compiled DOF indices |
| Child end results | public `PhysMember.sub_members`, child `d`, `f`, `T`, `L` | Source/physical/child/node/station provenance retained |
| Stations | `deflection(dx/dy/dz)`, `axial`, `shear(Fy/Fz)`, `torque`, `moment(My/Mz)` | Float64 values copied to portable typed DTOs; vendor objects never serialized |

All material/section properties and loads use SI. Passing canonical radians directly as
Pynite degrees would be wrong. An unrotated member is created through the public API;
its `T()[:3,:3]` supplies the actual default axes. With compiled target y and default y0/z0,
the required angle is `degrees(atan2(dot(y,z0), dot(y,y0)))`. Public `delete_member` and
`add_member` recreate it with that rotation. Both parent and actual children are checked
against all three compiled axes to absolute 2e-12. Horizontal, both vertical directions,
reversed and oblique beams with non-square sections are independently tested.

## Physical member splitting and topology

Upstream physical members automatically join **all existing collinear interior nodes**.
This can change intended connectivity. The frozen `split_at_existing_nodes` setting is
therefore false by default: an affected model is rejected with
`PHYSICAL_MEMBER_SPLIT_REQUIRES_OPT_IN`. Explicit true opts into this exact upstream
topology behavior; it does not mean general meshing, shell coupling or MPC support.

Each resulting child records source entity, compiled analysis ID, opaque physical and child
engine IDs, source endpoint IDs, parent station start/end, global-to-local axes and releases.
End releases belong only to the parent's first/last child. Child lengths must sum to source
length. Samples contain parent distance in m and global coordinates; both sides of an
internal child boundary remain separately represented. No engine-generated ID replaces a
canonical entity ID. Unused nodes without all six active frame DOFs are rejected in this
initial subset.

## Raw result signs and release semantics

Nodal translations/rotations and support force/moment fields are global three-component
vectors with m/rad/N/N*m units. Member axes are right-handed global-to-local rows. End
actions are public `f=k*d+FER`, ordered Fx,Fy,Fz,Mx,My,Mz at i followed by j, in local axes.
`local_joint_displacements` is public `d=T*D`; it is **not** a recovered vector of the
released internal end rotations. Released member displacement curves are taken from the
verified public field recovery, not interpolated from zero joint rotations.

Section sample scalars retain `section_sign_convention=pynite-3.2.0-public`. In the test
beam along global +X, tip loads Fx=1000, Fy=-1000, Fz=700 N and Mx=500 N*m give at x=1.5 m:

| Public section vector | Actual value |
| --- | --- |
| axial, Fy, Fz (N) | (-1000, 1000, -700) |
| torque, My, Mz (N*m) | (-500, -1050, 1500) |

Thus axial tension is negative in the public section samples, and My's cut sign differs
from the i-end action. Do not treat these raw scalar collections as a common section
traction vector, apply native 2D sign rules to them or combine different engines' raw data.
M11 must implement and verify that normalization explicitly.

## Runtime and verification limits

Each attempt builds one new FEModel3D, using no shared mutable engine or load cache.
Only explicitly requested combinations are created; no default `Combo 1` is accepted.
Compiled selfweight already contains density, A, gravity and pattern multiplier. The
adapter never calls `add_member_self_weight`, avoiding duplicate loading.

K is sparse float64 before constraints. Upstream stability checks are followed by a sparse
Jacobi-scaled free-block LU/one-norm condition estimate guard (default upper threshold
1e12) and an explicit free residual check (relative tolerance 1e-8). This condition estimate
is a lower estimate, not an exact condition number or an M11 quality certificate. The
guard performs an additional factorization; no single-factorization performance promise
is made for Pynite's multiple combinations. Unknown failures become safe
`ENGINE_EXECUTION_FAILED`; instability/non-finite data/failing residuals are rejected.
Vendor console output is captured during this offline attempt. Concurrent in-process
execution is not advertised; independent worker process isolation belongs to M14.

Limits: 6,000 active DOFs, 32 declared cases, node×element topology checks <=1,000,000,
case expansion <=100,000 operations, 2–101 stations per child (default 11). Known output
array lower bounds are checked against the frozen memory budget. Full memory/time/
cancellation enforcement remains M14. These limits are safeguards, not measured capacity.

Unsupported: 3D truss (no canonical formulation yet), planar/mixed/surface/MPC models,
translation releases, prescribed displacements, springs, material/nonlinear/second-order
effects, dynamics/mass sources, point member loads, nonuniform loads and envelopes. They
are rejected rather than removed. Even unused unsupported cases participate in whole-model
capability matching. No HTTP solve/job/result-publication route is added.

Actual numerical evidence and reproduction commands are in [examples/pynite](../examples/pynite/README.md),
with phase validation in [M10 implementation note](../implementation-notes/M10.md).
