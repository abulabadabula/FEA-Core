# Native CST and general planar quadrilateral examples

All fixtures are synthetic SI references, using `native-shell-3d` with frozen
`compiler.shell_policy="planar_surface_cartesian"`. The Cartesian-plane geometry,
behavior-specific DOFs and remaining limits are documented in the
[contract](../../docs/native-planar-surfaces.md).

| Case | Independent reference |
| --- | --- |
| triangle-membrane-pure | Two CST triangles in a unit strip; UX=F/(E*t*b)=1e-6 m |
| triangle-membrane-mixed | Same strip and two axial EB beams; UX=F/(E*t*b+2*E*A)=1/1.2e6 m |
| triangle-membrane-selfweight | Applied +X gravity; support resultant FX=-100 N, MZ=50 N·m |
| quad-membrane-pure | Trapezoid under exact constant continuum Nxx boundary tractions; n1 UX=1e-6 m |
| quad-shell-pure | Same trapezoid, constant Mxx boundary couples; n1 UZ=-0.0005 m |
| quad-shell-mixed | Constant cylindrical field plus independent EB bending/twist end couples, including skew top beam; same UZ |
| quad-shell-pressure | Unit pressure; support FZ=1.15 N, resultant MX=.665, MY=-.6 N·m |
| quad-shell-selfweight | Density/thickness/gravity yield 100 Pa; support resultants 100 times pressure case |

The trapezoid is `(0,0),(1,0),(1,1.3),(0,1)`, area 1.15, first area moments
`integral(x dA)=.6`, `integral(y dA)=.665`. Its four unit-pressure nodal force
magnitudes are `.275,.3,.3,.275`, not area/4. Reactions include support moments
and force lever arms. Selfweight and pressure checks use resultants rather than
inventing an exact displacement for a single trapezoidal pressure element.

From `backend/`, after installing the base wheel non-editably:

```powershell
.tools/native-planar-installed/Scripts/python.exe -I scripts/replay_native_planar.py
.tools/native-planar-installed/Scripts/python.exe -I -m fea_backend.cli solve-model examples/native-planar/quad-shell-pressure.json --engine native-shell-3d --request examples/native-planar/quad-shell-pressure.request.json --revision-id 00000000-0000-0000-0000-0000000008ff --normalize
```

The replay checks eight actual CLI and Windows Job Object runs, independent
displacements or six-component resultants, per-entity shell3/shell4 result identity,
and every installed application source byte. The base environment has no Pynite.
`installed-replay.json` records resource measurements, calibration receipt and
portable checksums. `acceptance.json` binds source/wheel/contracts/JUnit/PG evidence.
Historical native-shell/native-surfaces/native3d artifacts are preserved.
See [implementation note](../../implementation-notes/M23-planar.md).
