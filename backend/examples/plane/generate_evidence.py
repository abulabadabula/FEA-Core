"""Record executed M20 substage proof, without replacing any earlier module receipt."""

import argparse
import hashlib
import json
import math
import platform
import subprocess
from pathlib import Path
from uuid import UUID
from xml.etree import ElementTree

from fea_backend.domain.plane import PlaneSolveRequest, PlaneSolveResult
from fea_backend.postprocessing.version import implementation_hash as post_hash
from fea_backend.solvers.native.plane import implementation_hash

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def file_hash(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def sample(topology, mode, body=False):
    cells = (
        [["node:a", "node:b", "node:c", "node:d"]]
        if topology == "q4"
        else [["node:a", "node:b", "node:c"], ["node:a", "node:c", "node:d"]]
    )
    elements = [
        dict(
            id=f"cell:{i}", kind="surface", formulation=mode, node_ids=nodes, section_id="sec:plane"
        )
        for i, nodes in enumerate(cells)
    ]
    model = dict(
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[
            dict(id=f"node:{letter}", coordinates=[x, y, 0.0])
            for letter, x, y in (("a", 0.0, 0.0), ("b", 1.0, 0.0), ("c", 1.0, 1.0), ("d", 0.0, 1.0))
        ],
        materials=[dict(id="mat:elastic", E=200e9, nu=0.0 if body else 0.3, mass_density=1000.0)],
        sections=[
            dict(
                id="sec:plane",
                kind="surface",
                material_id="mat:elastic",
                thickness=0.1,
                behavior=mode,
            )
        ],
        elements=elements,
        supports=[
            dict(node_id="node:a", fixed_dofs=["UX", "UY"]),
            dict(node_id="node:d", fixed_dofs=["UX"]),
        ],
        load_patterns=[
            dict(
                id="pattern:1",
                name="Explicit synthetic benchmark",
                self_weight_multiplier=1.0 if body else 0.0,
            )
        ],
        loads=[],
        load_cases=[
            dict(
                id="case:1",
                kind="linear_static",
                patterns=[dict(pattern_id="pattern:1", factor=1.0)],
            )
        ],
    )
    if body:
        model["gravity"] = [2.0, 0.0, 0.0]
    return PlaneSolveRequest.model_validate(
        dict(
            revision_id=str(UUID(int=20)),
            model=model,
            edge_tractions=[]
            if body
            else [
                dict(
                    id="traction:right",
                    pattern_id="pattern:1",
                    element_id="cell:0",
                    edge=1,
                    traction=[1200.0, 0.0],
                )
            ],
        )
    )


def junit(path):
    root = ElementTree.parse(path)
    cases = list(root.iter("testcase"))
    assert cases and not any(
        case.find(name) is not None for case in cases for name in ("failure", "error", "skipped")
    )
    return dict(
        tests=len(cases),
        failures=0,
        errors=0,
        skipped=0,
        seconds=sum(float(s.attrib["time"]) for s in root.iter("testsuite")),
        sha256=file_hash(path),
        case_names=[c.attrib["name"] for c in cases],
        plane_case_names=[
            c.attrib["name"]
            for c in cases
            if c.attrib["classname"].startswith("tests.numerical.plane2d.")
        ],
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--runtime-python", type=Path, required=True)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    assert run.is_relative_to(ROOT / ".pg-test")
    runtime = json.loads((run / "result.json").read_text("utf-8"))
    assert runtime["exit_code"] == 0 and not runtime["timed_out"]
    assert runtime["stopped_after_tests"]
    ordinary = junit(ROOT / ".pytest_cache/m20-ordinary.xml")
    database = junit(run / "pytest.xml")
    plane_cases = ordinary["plane_case_names"]
    assert len(plane_cases) == 46
    assert ordinary["tests"] >= 712 and database["tests"] == 238
    assert all(
        runtime["test_totals"][k] == database[k] for k in ("tests", "failures", "errors", "skipped")
    )
    source = ROOT / "src/fea_backend"
    sources = sorted(source.rglob("*.py"))
    installed = {
        name: json.loads((ROOT / f".pytest_cache/m20-installed-{name}.json").read_text("utf-8-sig"))
        for name in ("base", "full")
    }
    package = json.loads((ROOT / ".pytest_cache/m20-package.json").read_text("utf-8-sig"))
    assert package == dict(
        editable=False,
        test_files=0,
        bytecode_files=0,
        numpy="2.5.4",
        scipy="1.18.1",
        pynite="3.2.0",
    )
    assert all(
        value["installed_sources_equal"] == len(sources)
        and value["isolated_native_child"]
        and value["local_artifact_roundtrip"]
        for value in installed.values()
    )
    observed = []
    for topology in ("cst", "q4"):
        for mode, body in (
            ("plane-stress", False),
            ("plane-strain", False),
            ("plane-stress", True),
        ):
            name = f"{topology}-{'body-force' if body else mode}"
            request = sample(topology, mode, body)
            path = HERE / f"{name}.request.json"
            path.write_text(request.model_dump_json(indent=2) + "\n", encoding="utf-8")
            raw = subprocess.check_output(
                [
                    str(args.runtime_python.resolve()),
                    "-m",
                    "fea_backend.cli",
                    "plane-solve",
                    str(path),
                ],
                text=True,
                timeout=60,
            )
            result = PlaneSolveResult.model_validate_json(raw)
            assert result.implementation_hash == implementation_hash()
            assert not result.publication_ready and not result.quality_certified
            dofs = result.dof_map.entries
            values = result.cases[0]
            force = sum(values.applied_loads[d.index] for d in dofs if d.dof == "UX")
            reaction = sum(values.reactions[d.index] for d in dofs if d.dof == "UX")
            expected_force = 200.0 if body else 120.0
            assert math.isclose(force, expected_force, rel_tol=1e-12)
            assert math.isclose(reaction, -expected_force, rel_tol=2e-12)
            if not body:
                expected_u = (1.0 - 0.3**2 if mode == "plane-strain" else 1.0) * 1200.0 / 200e9
                ux = next(
                    values.displacements[d.index]
                    for d in dofs
                    if d.node_id == "node:c" and d.dof == "UX"
                )
                assert math.isclose(ux, expected_u, rel_tol=3e-11)
                for element in result.plane_elements:
                    for point in element.points:
                        assert math.isclose(point.stress[0], 1200.0, rel_tol=3e-11)
                        assert math.isclose(
                            point.sigma_zz, 360.0 if mode == "plane-strain" else 0.0, abs_tol=1e-9
                        )
            else:
                ux, expected_u = None, None
            (HERE / f"{name}.result.json").write_text(
                result.model_dump_json(indent=2) + "\n", encoding="utf-8"
            )
            observed.append(
                dict(
                    name=name,
                    force_x_N=force,
                    reaction_x_N=reaction,
                    expected_force_x_N=expected_force,
                    corner_ux_m=ux,
                    expected_corner_ux_m=expected_u,
                    request_hash=result.request_hash,
                    result_sha256=file_hash(HERE / f"{name}.result.json"),
                )
            )
    historical = json.loads((ROOT / "examples/proposals/acceptance.json").read_text("utf-8"))
    kernel_hash = file_hash(source / "solvers/pynite_adapter/engine.py")
    assert kernel_hash == historical["pynite_kernel_hash"]
    assert post_hash() == historical["postprocessor_implementation_hash"]
    tree = hashlib.sha256()
    for path in sources:
        tree.update(
            path.relative_to(source).as_posix().encode() + b"\0" + path.read_bytes() + b"\0"
        )
    value = dict(
        module="M20",
        status="PARTIAL",
        substage="offline_CST_Q4_raw",
        platform=platform.platform(),
        python=platform.python_version(),
        source_files=len(sources),
        source_tree_hash="sha256:" + tree.hexdigest(),
        plane_implementation_hash=implementation_hash(),
        ordinary=ordinary,
        database=database,
        matched_plane_test_names=plane_cases,
        installed=installed,
        installed_package_metadata=package,
        postgres_receipt=str((run / "result.json").relative_to(ROOT)),
        postgres_stopped=True,
        observed=observed,
        pynite_kernel_hash=kernel_hash,
        postprocessor_implementation_hash=post_hash(),
        historical_receipts={
            str(p.relative_to(ROOT)): file_hash(p)
            for p in (
                ROOT / "examples/runtime/acceptance.json",
                ROOT / "examples/release/acceptance.json",
                ROOT / "examples/release/benchmark.json",
                ROOT / "examples/recovery/acceptance.json",
                ROOT / "examples/proposals/acceptance.json",
            )
        },
        dependency_lock_hash=file_hash(ROOT / "uv.lock"),
        domain_schemas=len(list((ROOT / "contracts").glob("*.schema.json"))),
        http_paths=len(json.loads((ROOT / "contracts/openapi.json").read_text("utf-8"))["paths"]),
        production_plane_capability=False,
        G1_accepted=False,
        G2_accepted=False,
        next="portable plane raw data, shared quality/provenance, frozen plan/worker publication",
    )
    (HERE / "acceptance.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            dict(
                ordinary=ordinary["tests"],
                database=database["tests"],
                examples=len(observed),
                source_files=len(sources),
            )
        )
    )


if __name__ == "__main__":
    main()
