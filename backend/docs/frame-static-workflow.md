# Native frame static workflow (R05)

Current scope: existing native-2d/native-3d prismatic elastic Euler–Bernoulli frames, Windows local small models. Numerical kernels, sparse assembly, releases, recovery, quality, job queue, child isolation, publication and queries are reused. R03's explicit Timoshenko route remains separate; shells, complex MPC and building workflows are certified in later steps. Current evidence and platform limitations are indexed in `examples/native-completion/R05/acceptance.json`.

## Explicit frontend inputs

Both current workspace model formats accept optional `gravity: [gx, gy, gz]` in **global m/s²**, independently of the kN force unit. The analysis workflow on the left edits this model data; Apply, save/export/import and undo/redo use the existing model history. Undefined gravity stays undefined. A nonzero self-weight multiplier requires a nonzero explicit vector and explicit positive density; there is no inferred Earth gravity or density. Planar gravity has zero Z.

The existing 2D version-1 profile adds optional frame `massDensity` in kg/m³ and `releasesI`/`releasesJ` arrays containing at most local `RZ`. The left frame inspector edits them. E remains kN/m², A m², Iz m⁴, nodal force kN, nodal moment kN·m and uniform frame force kN/m. Boundary conversion occurs once. Area density is accepted as the same optional material quantity; R05 does not certify wider Area analysis behavior.

3D continues using the full `{model, library}` snapshot. Library E is MPa, area mm², inertia and explicit J mm⁴, density kg/m³, local-axis rotation degrees; nodal forces/moments and full-span distributed forces retain the existing kN boundary. Library Ix maps to local Iy, library Iy to local Iz. An explicit reliable J is required; missing J or shear data is never estimated. R05 examples use synthetic Custom uncoupled section properties with an explicit J source.

Old geometry-only files omit all new optional fields and remain readable. Split Frame preserves only the original outer releases and all material/density data; Combine refuses to remove an internal release or merge different densities. No geometry edit invents restraints, weak springs or mass.

## Frozen plan parameters

The existing review selector accepts static cases and applicable `linear_add` combinations. It excludes dynamic cases and envelopes from this static request path. The backend still validates every declared model feature and the complete case DAG.

Optional prescribed support translations/rotations are entered on the left using existing restrained node/DOF pairs, in m/rad. Blank/nonfinite/duplicate or no-longer-restrained targets prevent review. They are compiler settings frozen with the plan, not new supports. Changing values, case or engine invalidates review; changing geometry, gravity, density or releases requires saving a revision and reviewing again. A common nonzero boundary baseline is applied once. Combinations that improperly rescale it remain rejected by the existing native implementation.

Refresh restores frozen displacement values and the selected case/combination. An unsubmitted restored plan requires review again; a committed submission restores its job instead of claiming a changed selection. Ambiguous POST responses retry the original frozen plan with the same persisted idempotency key. A new source never relabels an old result. Queued cancellation and cancellation/revocation before the final publication transaction cannot expose a successful result.

## Results and failure semantics

Nodal translations/rotations use global UX/UY/UZ and RX/RY/RZ, in m/rad. Reactions use global FX/FY/FZ and MX/MY/MZ, in N/N·m. Member fields use local axes: displacement `dx/dy/dz`, rotation `rx/ry/rz`, force `N/Vy/Vz` and moment `T/My/Mz`. The table labels the coordinate system, location, case, station and unit. Inactive components are null with availability=false; joint rotations and released internal rotations are different quantities.

Result queries are bounded scans: an empty page may still have a next cursor. Follow the cursor. Station filters select stored samples, not interpolation; control-station floating-point values should not be treated as an exact decimal point-query API. Native recovery includes the distributed-load particular solution and independent control stations, rather than linear interpolation of nodal displacement.

The job panel shows actual phase, stable error code, frozen revision and attempt count. Numerical instability explains that restraints, releases and connectivity need inspection; it never publishes a fabricated zero result. Successful outputs retain revision/plan/attempt and exact implementation provenance.

## Independent acceptance basis

Synthetic fixtures explicitly define L=3 m, E=200 GPa, A=.01 m², Iy=4e-6 m⁴, Iz=8e-6 m⁴, J=1e-5 m⁴, nu=.3 and rho=7850 kg/m³. Inputs explicitly include g=9.80665 m/s² for self-weight tests. Expected values use elementary integrals: axial FL/EA, torsion TL/GJ, tip-force bending FL³/(3EI), end-moment bending ML²/(2EI), cantilever UDL qL⁴/(8EI), and released simply-supported UDL 5qL⁴/(384EI). Axis rotation is an independent right-handed coordinate transformation.

The browser affine combination is .4 of the tip-force case plus .6 of the UDL case with a common +.002 m UY support baseline. The 2D expected tip UY is -.0021484375 m; the 3D test rolls the nonsquare section 90 degrees and expects -.006296875 m. HTTP, SDK and UI read the same formal native results. Browser response-loss/cancel timing is fault injection around real HTTP; numerical values and API responses are not mocked. Separate real PG tests verify all force/moment directions, 37-degree roll, self-weight, releases, idempotent publication and negative boundaries.

Do not interpret these software verification fixtures as engineering project inputs. They do not certify Linux execution, cloud deployment, arbitrary nonlinear/dynamic analysis, general asymmetric section coupling or engineering-scale reliability. R02's Windows access-violation issue remains open; successful functional runs do not close it.
