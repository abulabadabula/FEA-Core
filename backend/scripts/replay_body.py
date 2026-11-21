"""Installed Body offline CLI references; no test imports or spatial/Worker solve claim."""

import argparse
import copy
import hashlib
import json
import math
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples/body"
REVISION = "00000000-0000-0000-0000-0000000008ac"


def columns(dx=2, dy=2):
    return dict(
        schema_version="fea-model/1.0",
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[
            dict(id="a0", coordinates=[0, 0, 0]),
            dict(id="r", coordinates=[0, 1, 0]),
            dict(id="a1", coordinates=[dx, dy, 0]),
            dict(id="s", coordinates=[dx, dy + 1, 0]),
        ],
        materials=[dict(id="m", E=1000)],
        sections=[dict(id="sec", kind="frame2d", material_id="m", A=1, Iz=1)],
        elements=[
            dict(id="e0", kind="frame2d", node_ids=["a0", "r"], section_id="sec"),
            dict(id="e1", kind="frame2d", node_ids=["a1", "s"], section_id="sec"),
        ],
        supports=[
            dict(node_id="a0", fixed_dofs=["UX", "UY", "RZ"]),
            dict(node_id="a1", fixed_dofs=["UX", "UY", "RZ"]),
        ],
        constraints=[
            dict(
                id="floor",
                kind="Body",
                node_ids=["r", "s"],
                dofs=["UX", "UY", "RZ"],
                body=dict(reference_node_id="r"),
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
        revision_id=REVISION,
        compiler=dict(constraint_policy="body_rigid_offline"),
    )


def benchmarks():
    yield (
        "eccentric",
        request(),
        dict(
            c=[
                ("r", "RZ", 1 / 280),
                ("r", "UX", 1 / 560),
                ("s", "UX", -3 / 560),
                ("s", "UY", 1 / 280),
                ("s", "RZ", 1 / 280),
            ]
        ),
    )
    yield (
        "aligned",
        request(columns(dy=0)),
        dict(
            c=[("r", "RZ", 1 / 40), ("s", "UX", -1 / 80), ("s", "UY", 1 / 40), ("s", "RZ", 1 / 40)]
        ),
    )
    given = request()
    given["model"]["supports"].append(dict(node_id="r", fixed_dofs=["RZ"]))
    given["compiler"]["prescribed_displacements"] = [dict(node_id="r", dof="RZ", value=0.01)]
    yield (
        "rotation",
        given,
        dict(c=[("r", "RZ", 0.01), ("s", "UX", -0.015), ("s", "UY", 0.01), ("s", "RZ", 0.01)]),
    )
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
            c=[("r", "RZ", 7 / 1500), ("s", "UY", 0.02)],
            reverse=[("r", "RZ", -1 / 3000), ("s", "UY", 0.02)],
        ),
    )
    fixed = request()
    fixed["model"]["supports"].append(dict(node_id="r", fixed_dofs=["UX", "UY", "RZ"]))
    fixed["compiler"]["prescribed_displacements"] = [
        dict(node_id="r", dof=d, value=v) for d, v in (("UX", 0.005), ("UY", 0.02), ("RZ", 0.01))
    ]
    yield (
        "fully-prescribed",
        fixed,
        dict(c=[("s", "UX", -0.015), ("s", "UY", 0.04), ("s", "RZ", 0.01)]),
    )
    released = request()
    released["model"]["elements"][1]["releases_j"] = ["RZ"]
    yield (
        "released",
        released,
        dict(
            c=[
                ("r", "RZ", 1 / 180),
                ("s", "RZ", 1 / 180),
                ("s", "UX", -1 / 90),
                ("s", "UY", 1 / 180),
            ]
        ),
    )
    for kind in ("uniform-local", "uniform-global", "self-weight"):
        req = request()
        if kind == "self-weight":
            req["model"]["materials"][0]["mass_density"] = 1
            req["model"]["gravity"] = [0, -10, 0]
            req["model"]["load_patterns"][0]["self_weight_multiplier"] = 1
        else:
            req["model"]["loads"].append(
                dict(
                    id="udl",
                    kind="uniform_frame",
                    pattern_id="p",
                    target_id="e1",
                    coordinate_system=kind.split("-")[1],
                    value=[-10, 0, 0] if kind == "uniform-local" else [0, -10, 0],
                )
            )
        theta = 1 / 280 if kind == "self-weight" else 19 / 5600
        yield (
            kind,
            req,
            dict(
                c=[
                    ("r", "RZ", theta),
                    ("s", "UX", -1.5 * theta),
                    ("s", "UY", -1 / 700 if kind == "self-weight" else 1 / 1120),
                ]
            ),
        )
    yield (
        "coincident-weld",
        request(columns(dx=0, dy=0)),
        dict(c=[("r", "RZ", 0.05), ("s", "RZ", 0.05), ("s", "UX", -0.025)]),
    )


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    def cli(*arguments, expected=0):
        done = subprocess.run(
            [str(args.python.resolve()), "-I", "-m", "fea_backend.cli", *map(str, arguments)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=90,
        )
        assert done.returncode == expected, (
            arguments,
            done.returncode,
            done.stderr,
            done.stdout[:500],
        )
        return json.loads(done.stdout)

    location = subprocess.run(
        [str(args.python.resolve()), "-I", "-c", "import fea_backend;print(fea_backend.__file__)"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert location.returncode == 0 and not Path(location.stdout.strip()).resolve().is_relative_to(
        ROOT / "src"
    )
    write(
        OUT / "runtime.json",
        dict(python=str(args.python.resolve()), package=location.stdout.strip(), noneditable=True),
    )
    caps = cli("body-capabilities")
    assert (
        caps["compilation_dimensions"] == [2, 3]
        and caps["solve_dimensions"] == [2]
        and not caps["production_enabled"]
        and not caps["pynite_enabled"]
    )
    write(OUT / "capabilities.json", caps)
    observations = []
    for name, req, expected in benchmarks():
        path = OUT / f"{name}.request.json"
        write(path, req)
        raw = cli("body-solve", path)
        raw_path = OUT / f"{name}.raw.json"
        write(raw_path, raw)
        check = cli("body-check", path, "--result", raw_path)
        write(OUT / f"{name}.check.json", check)
        assert (
            check["quality"]["status"] == "passed"
            and not raw["quality_certified"]
            and not raw["publication_ready"]
        )
        indices = {(d["node_id"], d["dof"]): d["index"] for d in raw["dof_map"]["entries"]}
        cases = {c["case_id"]: c for c in raw["cases"]}
        for case, values in expected.items():
            for node, dof, target in values:
                assert math.isclose(
                    cases[case]["displacements"][indices[node, dof]],
                    target,
                    rel_tol=2e-10,
                    abs_tol=1e-12,
                ), (name, node, dof)
        if name == "eccentric":
            assert math.isclose(
                cases["c"]["constraint_forces"][indices["r", "RZ"]], -75, rel_tol=1e-11
            )
        if name == "rotation":
            assert math.isclose(
                cases["c"]["support_reactions"][indices["r", "RZ"]], 180, rel_tol=1e-11
            )
        if name == "settlement":
            assert math.isclose(
                cases["c"]["support_reactions"][indices["s", "UY"]], 92 / 3, rel_tol=1e-11
            )
        if name == "fully-prescribed":
            assert raw["factorizations"] == 0 and raw["reduced_stiffness"] is None
        if name == "released":
            member = next(m for m in raw["members"] if m["entity_id"] == "e1")["cases"][0]
            assert abs(member["end_actions"][5]) < 1e-9 and math.isclose(
                member["local_displacements"][5], 1 / 60, rel_tol=1e-11
            )
        observations.append(dict(name=name, expected=expected, quality="passed"))
    spatial = json.loads(
        (ROOT / "examples/canonical/frame3d-cantilever.json").read_text(encoding="utf-8")
    )
    spatial["nodes"][1]["coordinates"] = [2, 3, 4]
    spatial["supports"] = []
    spatial["constraints"] = [
        dict(
            id="body",
            kind="Body",
            node_ids=["node:i", "node:j"],
            dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"],
            body=dict(reference_node_id="node:i"),
        )
    ]
    for prescribed in (False, True):
        model = copy.deepcopy(spatial)
        settings = dict(constraint_policy="body_rigid_offline")
        if prescribed:
            model["supports"] = [
                dict(node_id="node:i", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
            ]
            settings["prescribed_displacements"] = [dict(node_id="node:i", dof="RY", value=0.01)]
        label = "spatial-prescribed" if prescribed else "spatial-free"
        mp = OUT / f"{label}.model.json"
        sp = OUT / f"{label}.settings.json"
        write(mp, model)
        write(sp, settings)
        compiled = cli("compile-model", mp, "--settings", sp, "--revision-id", REVISION)
        write(OUT / f"{label}.compiled.json", compiled)
        assert (
            compiled["report"]["compilation_ready"] and not compiled["report"]["stability_checked"]
        )
        mapping = compiled["model"]["body_reduction"]
        assert mapping["dimension"] == 3 and len(mapping["equations"]) == 6
        indices = {
            (d["node_id"], d["dof"]): d["index"] for d in compiled["model"]["dof_map"]["entries"]
        }
        if prescribed:
            assert not mapping["representatives"]
            for dof, target in (
                ("UX", 0.04),
                ("UY", 0),
                ("UZ", -0.02),
                ("RX", 0),
                ("RY", 0.01),
                ("RZ", 0),
            ):
                assert math.isclose(
                    mapping["offsets"][indices["node:j", dof]], target, abs_tol=1e-12
                )
        else:
            reference = [0.01, 0.02, 0.03, 0.1, 0.2, 0.3]
            for dof, target in (
                ("UX", -0.09),
                ("UY", 0.22),
                ("UZ", -0.07),
                ("RX", 0.1),
                ("RY", 0.2),
                ("RZ", 0.3),
            ):
                actual = (
                    sum(
                        t["coefficient"] * reference[t["column"]]
                        for t in mapping["rows"][indices["node:j", dof]]
                    )
                    + mapping["offsets"][indices["node:j", dof]]
                )
                assert math.isclose(actual, target, abs_tol=1e-12), (dof, actual, target)
        observations.append(dict(name=label, compilation_only=True, spatial_solve=False))
    for name in ("reference", "conflict", "overlap", "equal", "inactive", "mechanism", "3d"):
        req = request()
        model = req["model"]
        if name == "reference":
            model["constraints"][0].pop("body")
            codes = ["BODY_REFERENCE_REQUIRED"]
        elif name == "conflict":
            model["supports"] += [dict(node_id=n, fixed_dofs=["RZ"]) for n in ("r", "s")]
            req["compiler"]["prescribed_displacements"] = [dict(node_id="s", dof="RZ", value=0.01)]
            codes = ["MPC_PRESCRIBED_CONFLICT"]
        elif name == "overlap":
            other = copy.deepcopy(model["constraints"][0])
            other["id"] = "other"
            other["body"]["reference_node_id"] = "s"
            model["constraints"].append(other)
            codes = ["MPC_OVERLAPPING_GROUP"]
        elif name == "equal":
            model["constraints"][0].pop("body")
            model["constraints"][0]["kind"] = "Equal"
            codes = ["UNSUPPORTED_FEATURE"]
        elif name == "inactive":
            model["sections"].append(dict(id="truss", kind="truss2d", material_id="m", A=1))
            model["elements"][1].update(kind="truss2d", section_id="truss")
            model["supports"][1]["fixed_dofs"] = ["UX", "UY"]
            codes = ["MPC_INACTIVE_DOF"]
        elif name == "mechanism":
            model["supports"] = []
            codes = ["NUMERICAL_INSTABILITY", "NUMERICAL_ILL_CONDITIONED"]
        else:
            req["model"] = spatial
            codes = ["BODY_SPATIAL_SOLVE_UNAVAILABLE"]
        path = OUT / f"invalid-{name}.request.json"
        write(path, req)
        rejected = cli("body-solve", path, expected=2)
        assert rejected["code"] in codes
        (write(OUT / f"invalid-{name}.rejected.json", rejected))
        observations.append(dict(name=name, rejected_code=rejected["code"]))
    forged = json.loads((OUT / "eccentric.raw.json").read_text(encoding="utf-8"))
    forged["cases"][0]["constraint_forces"][0] += 10
    write(OUT / "forged.raw.json", forged)
    check = cli(
        "body-check",
        OUT / "eccentric.request.json",
        "--result",
        OUT / "forged.raw.json",
        expected=2,
    )
    assert check["quality"]["status"] == "failed"
    write(OUT / "forged.check.json", check)
    write(
        OUT / "replay.json",
        dict(
            scope=(
                "Installed offline 2D Body solve/check and 3D compilation; "
                "no spatial solve, production publication or Worker-isolation claim"
            ),
            observations=observations,
            forged_result_rejected=True,
            files={
                p.name: "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(OUT.glob("*.json"))
                if p.name not in {"acceptance.json", "replay.json"}
            },
        ),
    )
    print(
        json.dumps(
            dict(
                installed_planar_benchmarks=10,
                installed_spatial_compilations=2,
                rejected_inputs=7,
                forged_result_rejected=True,
            )
        )
    )


if __name__ == "__main__":
    main()
