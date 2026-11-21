"""Replay small SI benchmarks through an installed Equal CLI, without test imports."""

import argparse
import copy
import hashlib
import json
import math
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples/equal"


def bars(count=2):
    model = dict(
        schema_version="fea-model/1.0",
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[],
        materials=[dict(id="m", E=1000)],
        sections=[],
        elements=[],
        supports=[],
        constraints=[],
        load_patterns=[dict(id="p", name="axial", self_weight_multiplier=0)],
        loads=[
            dict(
                id="f",
                kind="nodal",
                pattern_id="p",
                target_id="b0",
                force=[300, 0, 0],
                moment=[0, 0, 0],
            )
        ],
        load_cases=[dict(id="c", kind="linear_static", patterns=[dict(pattern_id="p", factor=1)])],
    )
    for i in range(count):
        model["nodes"].extend(
            [dict(id=f"a{i}", coordinates=[0, i, 0]), dict(id=f"b{i}", coordinates=[1, i, 0])]
        )
        model["sections"].append(dict(id=f"s{i}", kind="truss2d", material_id="m", A=i + 1))
        model["elements"].append(
            dict(id=f"e{i}", kind="truss2d", node_ids=[f"a{i}", f"b{i}"], section_id=f"s{i}")
        )
        model["supports"].extend(
            [
                dict(node_id=f"a{i}", fixed_dofs=["UX", "UY"]),
                dict(node_id=f"b{i}", fixed_dofs=["UY"]),
            ]
        )
        if i:
            model["constraints"].append(
                dict(id=f"tie{i}", kind="Equal", node_ids=[f"b{i - 1}", f"b{i}"], dofs=["UX"])
            )
    return dict(
        revision_id="00000000-0000-0000-0000-0000000000dc",
        model=model,
        compiler=dict(constraint_policy="equal_2d_offline"),
    )


def benchmarks():
    basic = bars()
    yield "axial", basic, dict(c=dict(uy=None, ux=0.1, multipliers=[200], reactions=[-100, -200]))
    settlement = bars()
    settlement["compiler"]["prescribed_displacements"] = [dict(node_id="a0", dof="UX", value=0.2)]
    settlement["model"]["load_cases"].append(
        dict(id="reverse", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
    )
    yield "settlement", settlement, dict(c=dict(ux=1 / 6), reverse=dict(ux=1 / 60))
    fixed = bars()
    fixed["model"]["supports"][1]["fixed_dofs"].append("UX")
    fixed["compiler"]["prescribed_displacements"] = [dict(node_id="b0", dof="UX", value=0.05)]
    yield "prescribed", fixed, dict(c=dict(ux=0.05, multipliers=[100], reduced_dofs=0))
    chain = bars(3)
    chain["model"]["loads"][0]["force"] = [600, 0, 0]
    yield "chain", chain, dict(c=dict(ux=0.1, multipliers=[500, 300]))
    for hinge in (False, True):
        req = bars()
        model = req["model"]
        for i in range(2):
            model["sections"][i].update(kind="frame2d", Iz=i + 1)
            model["elements"][i]["kind"] = "frame2d"
            model["supports"][2 * i]["fixed_dofs"].append("RZ")
            model["supports"][2 * i + 1]["fixed_dofs"] = []
        model["constraints"][0]["dofs"] = ["UY", "RZ"]
        model["loads"][0].update(force=[0, -900, 0], moment=[0, 0, 30 if hinge else 0])
        if hinge:
            model["elements"][1]["releases_j"] = ["RZ"]
        yield (
            "frame-hinge" if hinge else "frame",
            req,
            dict(c=dict(uy=-0.095 if hinge else -0.1, rz=-0.135 if hinge else -0.15)),
        )


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True, help="Non-editable installed Python")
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
        assert done.returncode == expected, (arguments, done.returncode, done.stderr, done.stdout)
        return json.loads(done.stdout)

    capabilities = cli("equal-capabilities")
    assert not capabilities["production_enabled"] and not capabilities["publication_ready"]
    write(OUT / "capabilities.json", capabilities)
    observations = []
    for name, request, expected in benchmarks():
        path = OUT / f"{name}.request.json"
        write(path, request)
        raw = cli("equal-solve", path)
        raw_path = OUT / f"{name}.raw.json"
        write(raw_path, raw)
        checked = cli("equal-check", path, "--result", raw_path)
        assert checked["quality"]["status"] == "passed"
        assert not raw["quality_certified"] and not raw["publication_ready"]
        write(OUT / f"{name}.check.json", checked)
        index = {(d["node_id"], d["dof"]): d["index"] for d in raw["dof_map"]["entries"]}
        for case in raw["cases"]:
            ref = expected[case["case_id"]]
            for key, axis in (("ux", "UX"), ("uy", "UY"), ("rz", "RZ")):
                if ref.get(key) is not None:
                    for node in ("b0", "b1"):
                        actual = case["displacements"][index[node, axis]]
                        assert math.isclose(actual, ref[key], rel_tol=1e-11, abs_tol=1e-12)
            if "multipliers" in ref:
                for actual, target in zip(
                    case["equation_multipliers"], ref["multipliers"], strict=True
                ):
                    assert math.isclose(actual, target, rel_tol=1e-11, abs_tol=1e-10)
            for i, target in enumerate(ref.get("reactions", [])):
                assert math.isclose(
                    case["support_reactions"][index[f"a{i}", "UX"]], target, rel_tol=1e-11
                )
            if "reduced_dofs" in ref:
                assert len(case["reduced_displacements"]) == ref["reduced_dofs"]
        observations.append(dict(name=name, expected=expected, quality="passed"))
    for name, code in (
        ("body", "UNSUPPORTED_FEATURE"),
        ("duplicate", "MPC_DUPLICATE_EQUATION"),
        ("mechanism", "NUMERICAL_INSTABILITY"),
        ("conflict", "MPC_PRESCRIBED_CONFLICT"),
    ):
        request = bars()
        model = request["model"]
        if name == "body":
            model["constraints"][0]["kind"] = "Body"
        elif name == "duplicate":
            extra = copy.deepcopy(model["constraints"][0])
            extra["id"] = "extra"
            model["constraints"].append(extra)
        elif name == "mechanism":
            for support in model["supports"]:
                support["fixed_dofs"] = ["UY"]
        else:
            for i in (1, 3):
                model["supports"][i]["fixed_dofs"].append("UX")
            request["compiler"]["prescribed_displacements"] = [
                dict(node_id="b0", dof="UX", value=0.1)
            ]
        path = OUT / f"{name}.request.json"
        write(path, request)
        rejected = cli("equal-solve", path, expected=2)
        assert rejected["code"] == code
        write(OUT / f"{name}.rejected.json", rejected)
        observations.append(dict(name=name, expected_code=code, exit_code=2))
    write(
        OUT / "replay.json",
        dict(
            scope="installed offline CLI; no Worker isolation, plan, job or result publication",
            observations=observations,
            files={
                p.name: "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(OUT.glob("*.json"))
                if p.name not in {"replay.json", "acceptance.json"}
            },
        ),
    )
    print(json.dumps(dict(installed_cli_benchmarks=6, rejected=4, directory=str(OUT))))


if __name__ == "__main__":
    main()
