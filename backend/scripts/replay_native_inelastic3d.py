"""Installed no-Pynite replay: modal history, hinge pushover, J2 shells, direct history."""

import importlib.metadata
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import UUID

from fea_backend.solvers.native.advanced3d.inelastic_api import InelasticDocument, analyze
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.native.shell.verification import surface_benchmark

ROOT = Path(__file__).resolve().parents[1]


def documents():
    frame = benchmark_model()
    frame["loads"][0]["force"] = [0, 1, 0]
    hinge = dict(
        id="hinge",
        element_id="member:1",
        end="I",
        axis="RZ",
        stiffness_nm_rad=1e7,
        yield_moment_nm=1000.0,
        hardening_ratio=0.02,
    )
    mass = dict(nodal=[dict(node_id="node:j", mass_kg=1000)])
    grid = dict(
        dt=0.002,
        steps=200,
        output_stride=10,
        excitations=[
            dict(
                direction="UY",
                scale_m_s2=2.0,
                extrapolation="reject",
                function=dict(
                    id="record",
                    kind="time_history",
                    damping=0.0,
                    points=[[0, 0], [0.05, 1], [0.15, -1], [0.3, 0], [0.4, 0]],
                ),
            )
        ],
    )
    paths = [
        dict(
            id="hinge-cycle",
            case_id="case:1",
            control="load",
            targets=[100, 400, 800, 0, -800, 0],
            constitutive=dict(hinges=[hinge]),
        ),
        dict(
            id="pushover",
            case_id="case:1",
            control="displacement",
            control_node="node:j",
            control_dof="UY",
            targets=[0.0001, 0.001, 0.005, 0.01],
            constitutive=dict(hinges=[hinge]),
        ),
    ]
    shell = surface_benchmark("Shell-Thick")
    shell["supports"] = [
        dict(
            node_id=f"n{i}",
            fixed_dofs=["UZ", "RX", "RY"] + (["UX", "UY"] if i == 0 else ["UX"] if i == 3 else []),
        )
        for i in range(4)
    ]
    shell["loads"] = [
        dict(
            id=f"load{i}",
            kind="nodal",
            pattern_id="pattern",
            target_id=f"n{i}",
            force=[0.5, 0, 0],
            moment=[0, 0, 0],
        )
        for i in (1, 2)
    ]
    layer = dict(thickness=0.05, E=1e7, nu=0.0, yield_stress=100.0, hardening_pa=1e5)
    inputs = {
        "frame": dict(
            model=frame,
            analysis=dict(
                modal_histories=[
                    dict(
                        id="modal-history", mass=mass, modal=dict(modes=3), grid=grid, damping=0.05
                    )
                ],
                static_paths=paths,
                direct_histories=[
                    dict(
                        id="nonlinear-history",
                        mass=mass,
                        constitutive=dict(hinges=[hinge]),
                        grid=grid,
                        damping_mass_per_s=0.2,
                    )
                ],
            ),
        ),
        "layered-shell": dict(
            model=shell,
            analysis=dict(
                static_paths=[
                    dict(
                        id="layered-push",
                        case_id="case",
                        control="displacement",
                        control_node="n1",
                        control_dof="UX",
                        targets=[1e-6, 1e-4, 2e-4],
                        constitutive=dict(shells=[dict(element_id="shell", layers=[layer, layer])]),
                    )
                ]
            ),
        ),
    }
    return {
        name: InelasticDocument.model_validate(
            dict(**value, revision_id=str(UUID(int=2829)), compiler=POLICY.model_dump(mode="json"))
        )
        for name, value in inputs.items()
    }


def main():
    assert not any(
        dist.metadata["Name"].casefold() == "pynitefea"
        for dist in importlib.metadata.distributions()
    )
    out = ROOT / "examples/native-inelastic"
    out.mkdir(exist_ok=True)
    records = []
    with tempfile.TemporaryDirectory(prefix="inelastic-replay-", dir=ROOT / ".tools") as temp:
        for name, document in documents().items():
            source = out / f"{name}.request.json"
            target = Path(temp) / f"{name}.result.json"
            source.write_text(document.model_dump_json(indent=2) + "\n", encoding="utf-8")
            process = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-m",
                    "fea_backend.solvers.native.advanced3d.inelastic_api",
                    str(source),
                    str(target),
                ],
                capture_output=True,
                text=True,
                timeout=120,
            )
            assert process.returncode == 0, process.stdout + process.stderr
            result = json.loads(target.read_text())
            assert result == analyze(document)
            (out / f"{name}.result.json").write_text(
                json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
            )
            records.append(
                dict(
                    name=name,
                    exit_code=process.returncode,
                    input_hash=result["input_hash"],
                    analyses=[r["analysis"] for r in result["results"]],
                )
            )
    (out / "InelasticDocument.schema.json").write_text(
        json.dumps(InelasticDocument.model_json_schema(), indent=2) + "\n", encoding="utf-8"
    )
    (out / "installed-replay.json").write_text(
        json.dumps(
            dict(
                pynite_installed=False,
                python=sys.executable,
                execution="local CLI and Python API; not application Worker",
                records=records,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps(records))


if __name__ == "__main__":
    main()
