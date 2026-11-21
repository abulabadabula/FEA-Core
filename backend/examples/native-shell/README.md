# Native MITC4 shell / spatial EB replay

`native-shell-3d` executes explicit Cartesian-plane rectangular `Shell-Thick`
elements and compatible shared-node spatial EB beams in one native sparse system.
No Pynite extra is required. See [scope/formulation/units](../../docs/native-shell-3d.md).

From `backend`, using the existing locked Python 3.12 environment:

```powershell
.venv/Scripts/python.exe -m fea_backend.cli solve-model examples/native-shell/pure.json --engine native-shell-3d --request examples/native-shell/pure.request.json --revision-id 00000000-0000-0000-0000-000000000023 --normalize
```

Each canonical input is frozen separately from its compiler/request settings:

| Input | Independent reference |
| --- | --- |
| `pure.json` | Unit end moment on a 1 m square strip, E=10 MPa, nu=0, t=0.1 m: tip UZ=-0.0006 m, RY=0.0012 rad; MXX=1 N*m/m; top SXX=600 Pa |
| `mixed.json` | Same shell plus two side beams, each EIy=100 N*m2: tip UZ=-1/(2*(833.333333333333+200)) m |
| `pressure.json` | Compressive normal pressure 2 Pa over 1 m2: support resultant FZ=+2 N |
| `selfweight.json` | rho=100 kg/m3, t=0.1 m, gZ=-10 m/s2: support resultant FZ=+100 N |
| `settlement.json` | Root UZ=+0.002 m plus the unit moment: tip UZ=+0.0014 m |

Requests explicitly freeze `shell_policy="mitc4_rectangular_cartesian"` and the
native shell engine. Both service/Worker allowlists must contain `native-shell-3d`.
An old beam/Pynite plan is not relabeled or overwritten.

To regenerate synthetic inputs and replay CLI plus actual Windows isolated solves,
select the interpreter of the installation being verified:

```powershell
.tools/native-shell-installed/Scripts/python.exe -I scripts/replay_native_shell.py
.tools/native-shell-installed/Scripts/python.exe -I scripts/check_shell_releases.py
```

`installed-replay.json` retains actual observations, expected values, portable result
checksums, process resource measurements and the calibration receipt. Each stress
field records its local axes, exact Gauss point and top/bottom surface. The raw stage
is uncertified; successful publication also needs frozen shared quality checks.

`release-checks.json` separately records three stable RX/RY/RZ beam-release
checks through the installed adapter and independent quality path. The RY root
hinge reference is a 2x2 system from strip shear/bending energy plus two condensed
EB beams; these checks are distinct from the five isolated Worker replays.

See [M23 note](../../implementation-notes/M23.md) and `acceptance.json` for executed
tests and unverified boundaries. Small synthetic references are not a general
curved-shell, nonlinear, dynamic or design-code certification.
