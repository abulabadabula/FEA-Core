# Native rectangular surface behavior examples

The synthetic fixtures use `native-shell-3d`, explicitly frozen
`compiler.shell_policy="rectangular_surface_cartesian"`, and common SI units.
See [behavior contract](../../docs/native-surface-behaviors.md) for effective DOFs,
loads, Adini nonconformity, result positions and limitations.

| Fixture | Independent reference at n1 |
| --- | --- |
| membrane-pure | UX=F*L/(E*t*b) |
| membrane-mixed | UX=F*L/(E*t*b+2*E*A_beam) |
| plate-thin-pressure | UZ=-q*b*L^4/(8*EI_plate), nu=0 |
| plate-thin-mixed | UZ=-M*L²/(2*(EI_plate+2*EI_beam)), nu=0 |
| shell-thin-selfweight | UZ=-rho*t*g*b*L^4/(8*EI_plate), nu=0 |
| shell-thin-mixed | UZ=-M*L²/(2*(EI_plate+2*EI_beam)), nu=0 |

All loads, supports and material values belong to these synthetic references.
They do not describe a customer structure. Thin plate shear compliance is zero
by Kirchhoff theory, unlike the shear-deformable MITC4 benchmark.

From `backend/`, use a non-editable installation with the existing base lock:

```powershell
.tools/native-surfaces-installed/Scripts/python.exe -I scripts/replay_native_surfaces.py
.tools/native-surfaces-installed/Scripts/python.exe -I -m fea_backend.cli solve-model examples/native-surfaces/plate-thin-pressure.json --engine native-shell-3d --request examples/native-surfaces/plate-thin-pressure.request.json --revision-id 00000000-0000-0000-0000-0000000008fe --normalize
```

The replay executes both the CLI and an actual isolated Windows Worker for six
cases, checks independent analytical displacement, 4/9 integration-point and
top/bottom result identity, and records process measurements/checksums. It also
compares every installed application source file byte for byte with checkout.
The base installation contains no Pynite. `installed-replay.json` and
`acceptance.json` record the actual run; no historical native-shell/native3d
receipt is overwritten. See [implementation note](../../implementation-notes/M23-surfaces.md).
