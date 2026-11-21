"""Synthetic SI references through the installed diaphragm CLI, without test imports."""

import argparse
import copy
import hashlib
import json
import math
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples/diaphragm"


def columns(dy=2):
    return dict(
        schema_version="fea-model/1.0",
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[
            dict(id="a0", coordinates=[0, 0, 0]),
            dict(id="r", coordinates=[0, 1, 0]),
            dict(id="a1", coordinates=[2, dy, 0]),
            dict(id="s", coordinates=[2, dy + 1, 0]),
        ],
        materials=[dict(id="m", E=1000)],
        sections=[dict(id="sec", kind="frame2d", material_id="m", A=1, Iz=1)],
        elements=[
            dict(id="e0", kind="frame2d", node_ids=["a0", "r"], section_id="sec"),
            dict(id="e1", kind="frame2d", node_ids=["a1", "s"], section_id="sec"),
        ],
        supports=[dict(node_id=n, fixed_dofs=["UX", "UY", "RZ"]) for n in ("a0", "a1")],
        constraints=[
            dict(
                id="floor",
                kind="Diaphragm",
                node_ids=["r", "s"],
                dofs=["UX", "UY"],
                diaphragm=dict(plane="XY", reference_node_id="r"),
            )
        ],
        load_patterns=[dict(id="p", name="moment", self_weight_multiplier=0)],
        loads=[
            dict(
                id="f",
                kind="nodal",
                pattern_id="p",
                target_id="r",
                force=[0, 0, 0],
                moment=[0, 0, 100],
            )
        ],
        load_cases=[dict(id="c", kind="linear_static", patterns=[dict(pattern_id="p", factor=1)])],
    )


def request(model=None):
    return dict(
        model=model or columns(),
        revision_id="00000000-0000-0000-0000-0000000008a2",
        compiler=dict(constraint_policy="diaphragm_xy_2d_offline"),
    )


def benchmarks():
    mixed = request()
    mixed["model"]["sections"].append(dict(id="truss", kind="truss2d", material_id="m", A=1))
    mixed["model"]["elements"][1].update(kind="truss2d", section_id="truss")
    mixed["model"]["supports"][1]["fixed_dofs"] = ["UX", "UY"]
    yield (
        "mixed",
        mixed,
        dict(
            c=[("r", "RZ", 1 / 30), ("r", "UX", -1 / 60), ("s", "UX", -1 / 12), ("s", "UY", 1 / 30)]
        ),
    )
    for dy in (2, 0):
        theta = 1 / 180 if dy == 2 else 1 / 36
        ux = 0 if dy == 2 else -1 / 90
        yield (
            f"eccentric-{dy}",
            request(columns(dy)),
            dict(
                c=[
                    ("r", "UX", ux),
                    ("r", "UY", -theta),
                    ("r", "RZ", theta),
                    ("s", "UX", ux - dy * theta),
                    ("s", "UY", theta),
                    ("s", "RZ", 1 / 60),
                ]
            ),
        )
    fixed = request()
    fixed["model"]["supports"].append(dict(node_id="r", fixed_dofs=["RZ"]))
    fixed["compiler"]["prescribed_displacements"] = [dict(node_id="r", dof="RZ", value=0.01)]
    yield "rotation", fixed, dict(c=[("r", "RZ", 0.01), ("s", "UX", -0.02), ("s", "UY", 0.01)])
    settlement = request()
    settlement["model"]["supports"].append(dict(node_id="s", fixed_dofs=["UY"]))
    settlement["compiler"]["prescribed_displacements"] = [dict(node_id="s", dof="UY", value=0.02)]
    settlement["model"]["load_cases"].append(
        dict(id="reverse", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
    )
    yield (
        "settlement",
        settlement,
        dict(
            c=[("r", "RZ", 0.007), ("s", "UY", 0.02)],
            reverse=[("r", "RZ", -0.0005), ("s", "UY", 0.02)],
        ),
    )
    whole = request()
    whole["model"]["supports"] += [
        dict(node_id="r", fixed_dofs=["UX", "UY", "RZ"]),
        dict(node_id="s", fixed_dofs=["RZ"]),
    ]
    whole["compiler"]["prescribed_displacements"] = [
        dict(node_id="r", dof=d, value=v) for d, v in (("UX", 0.005), ("UY", 0.02), ("RZ", 0.01))
    ]
    yield (
        "fully-prescribed",
        whole,
        dict(c=[("s", "UX", -0.015), ("s", "UY", 0.04), ("s", "RZ", 0)]),
    )
    supports = request()
    supports["model"]["supports"] += [dict(node_id=n, fixed_dofs=["UX"]) for n in ("r", "s")]
    supports["compiler"]["prescribed_displacements"] = [dict(node_id="s", dof="UX", value=0.01)]
    yield "support-couple", supports, dict(c=[("r", "RZ", -0.005), ("s", "UX", 0.01)])
    released = request()
    released["model"]["elements"][1]["releases_j"] = ["RZ"]
    released["model"]["supports"].append(dict(node_id="s", fixed_dofs=["RZ"]))
    yield "released", released, dict(c=[("r", "RZ", 1 / 180), ("s", "RZ", 0), ("s", "UX", -1 / 90)])
    rotated = request()
    angle = 0.37
    for n in rotated["model"]["nodes"]:
        x, y, _ = n["coordinates"]
        n["coordinates"] = [
            math.cos(angle) * x - math.sin(angle) * y + 1e4,
            math.sin(angle) * x + math.cos(angle) * y - 2e4,
            0,
        ]
    yield (
        "rotated",
        rotated,
        dict(
            c=[
                ("r", "UX", math.sin(angle) / 180),
                ("r", "UY", -math.cos(angle) / 180),
                ("r", "RZ", 1 / 180),
            ]
        ),
    )


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True)
    args = parser.parse_args()
    executable = args.python.resolve()
    OUT.mkdir(parents=True, exist_ok=True)

    def cli(*arguments, expected=0):
        done = subprocess.run(
            [str(executable), "-I", "-m", "fea_backend.cli", *map(str, arguments)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=90,
        )
        assert done.returncode == expected, (
            arguments,
            done.returncode,
            done.stdout[:500],
            done.stderr,
        )
        return json.loads(done.stdout)

    capabilities = cli("diaphragm-capabilities")
    assert not capabilities["production_enabled"] and not capabilities["pynite_enabled"]
    write(OUT / "capabilities.json", capabilities)
    observations = []
    for name, req, expected in benchmarks():
        path = OUT / f"{name}.request.json"
        write(path, req)
        raw = cli("diaphragm-solve", path)
        result_path = OUT / f"{name}.raw.json"
        write(result_path, raw)
        assessment = cli("diaphragm-check", path, "--result", result_path)
        assert assessment["quality"]["status"] == "passed"
        assert not raw["quality_certified"] and not raw["publication_ready"]
        write(OUT / f"{name}.check.json", assessment)
        entries = {(d["node_id"], d["dof"]): d["index"] for d in raw["dof_map"]["entries"]}
        cases = {c["case_id"]: c for c in raw["cases"]}
        for case_id, values in expected.items():
            for node, axis, target in values:
                actual = cases[case_id]["displacements"][entries[node, axis]]
                assert math.isclose(actual, target, rel_tol=2e-10, abs_tol=1e-12), (
                    name,
                    node,
                    axis,
                    actual,
                    target,
                )
        if name == "eccentric-2":
            assert math.isclose(cases["c"]["equation_multipliers"][0], -100 / 3, rel_tol=1e-11)
            assert math.isclose(
                cases["c"]["constraint_forces"][entries["r", "RZ"]], -700 / 9, rel_tol=1e-11
            )
        if name == "settlement":
            assert math.isclose(
                cases["c"]["support_reactions"][entries["s", "UY"]], 26, rel_tol=1e-11
            )
        if name == "fully-prescribed":
            assert raw["factorizations"] == 0 and raw["reduced_stiffness"] is None
        if name == "released":
            member = next(m for m in raw["members"] if m["entity_id"] == "e1")["cases"][0]
            assert abs(member["end_actions"][5]) < 1e-9
            assert math.isclose(member["local_displacements"][5], 1 / 60, rel_tol=1e-11)
        observations.append(dict(name=name, expected=expected, quality="passed"))
    for name in ("reference", "conflict", "overlap", "body", "mechanism", "noncoplanar", "3d"):
        req = request()
        model = req["model"]
        if name == "reference":
            del model["constraints"][0]["diaphragm"]
            codes = ["DIAPHRAGM_REFERENCE_REQUIRED"]
        elif name == "conflict":
            model["supports"] += [
                dict(node_id="r", fixed_dofs=["UX", "RZ"]),
                dict(node_id="s", fixed_dofs=["UX"]),
            ]
            req["compiler"]["prescribed_displacements"] = [dict(node_id="r", dof="RZ", value=0.01)]
            codes = ["MPC_PRESCRIBED_CONFLICT"]
        elif name == "overlap":
            other = copy.deepcopy(model["constraints"][0])
            other["id"] = "other"
            other["diaphragm"]["reference_node_id"] = "s"
            model["constraints"].append(other)
            codes = ["MPC_OVERLAPPING_GROUP"]
        elif name == "body":
            model["constraints"][0]["kind"] = "Body"
            del model["constraints"][0]["diaphragm"]
            codes = ["UNSUPPORTED_FEATURE"]
        elif name == "mechanism":
            model["supports"] = []
            codes = ["NUMERICAL_INSTABILITY", "NUMERICAL_ILL_CONDITIONED"]
        else:
            model.update(
                dimension=3,
                coordinate_system=dict(plane="XYZ", up_axis="Z"),
                nodes=[
                    dict(id="a0", coordinates=[0, 0, 0]),
                    dict(id="r", coordinates=[1, 0, 1 if name == "noncoplanar" else 0]),
                ],
                sections=[dict(id="sec", kind="frame3d", material_id="m", A=1, Iy=1, Iz=1, J=1)],
                elements=[dict(id="e0", kind="frame3d", node_ids=["a0", "r"], section_id="sec")],
                supports=[dict(node_id="a0", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])],
            )
            model["materials"][0]["G"] = 500
            model["materials"][0]["nu"] = 0
            model["constraints"][0].update(
                node_ids=["a0", "r"], diaphragm=dict(plane="XY", reference_node_id="a0")
            )
            codes = ["DIAPHRAGM_NOT_COPLANAR" if name == "noncoplanar" else "UNSUPPORTED_FEATURE"]
        path = OUT / f"invalid-{name}.request.json"
        write(path, req)
        rejected = cli("diaphragm-solve", path, expected=2)
        assert rejected["code"] in codes, (name, rejected)
        write(OUT / f"invalid-{name}.rejected.json", rejected)
        observations.append(
            dict(name=name, expected_codes=codes, observed_code=rejected["code"], exit_code=2)
        )
    raw = json.loads((OUT / "eccentric-2.raw.json").read_text(encoding="utf-8"))
    raw["cases"][0]["constraint_forces"][0] += 10
    write(OUT / "forged.raw.json", raw)
    rejected = cli(
        "diaphragm-check",
        OUT / "eccentric-2.request.json",
        "--result",
        OUT / "forged.raw.json",
        expected=2,
    )
    assert rejected["quality"]["status"] == "failed"
    write(OUT / "forged.check.json", rejected)
    write(
        OUT / "replay.json",
        dict(
            scope="Installed offline CLI; no Worker isolation, plan/job or publication claim",
            observations=observations,
            forged_result_rejected=True,
            files={
                p.name: "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(OUT.glob("*.json"))
                if p.name not in {"replay.json", "acceptance.json"}
            },
        ),
    )
    print(
        json.dumps(dict(installed_cli_benchmarks=9, rejected_inputs=7, forged_result_rejected=True))
    )


if __name__ == "__main__":
    main()
